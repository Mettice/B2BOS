"""Approved replies, delayed locally. No provider POST before the deadline.

One claim per job. Ambiguous delivery is never retried automatically.
Only plain-text replies without attachments are supported by this adapter.
"""
import asyncio
from app.core.workspace import runtime
import os
import re
import logging
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses
from uuid import uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import Email, OutboxJob, ReplyDraftRecord, ZohoToken
from app.integrations.zoho.token_manager import get_valid_access_token
from app.repositories.user_repository import get_active_member
from app.services.message_direction import get_company_addresses

BLANK = re.compile(r"\[[^\[\]]+\]")
ATTACHMENT_PROMISE = re.compile(r"attach|enclos|joint|joins|anbei|anhang|angehängt|beigefügt|adjunt|allegat|załącz|bijlage|bijgevoegd|anexo", re.I)
logger = logging.getLogger(__name__)

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def undo_seconds():
    return max(5, min(60, int(os.getenv('SEND_UNDO_SECONDS', '10'))))


def addresses(value):
    return {address.lower() for _, address in getaddresses([value or '']) if address and '@' in address and '\n' not in address and '\r' not in address}


def _plan(db, draft_id):
    draft = db.get(ReplyDraftRecord, draft_id)
    if draft is None or draft.status != 'waiting':
        raise HTTPException(409, 'This reply is no longer waiting. Reload before approving.')
    emails = db.query(Email.message_id, Email.sender, Email.recipient, Email.subject).filter_by(
        account_id=draft.account_id, thread_id=draft.thread_id
    ).order_by(Email.received_at, Email.id).all()
    if not emails or emails[-1].message_id != draft.answers_message_id:
        raise HTTPException(409, 'The conversation changed. Review the latest reply before sending.')
    ours = get_company_addresses()
    inbound = next((email for email in reversed(emails) if addresses(email.sender) - ours), None)
    if inbound is None or len(addresses(inbound.sender)) != 1:
        raise HTTPException(400, 'A single reply recipient could not be determined. Use Copy and review it in your mailbox.')
    recipient = next(iter(addresses(inbound.sender)))
    candidates = addresses(inbound.recipient) & ours
    if not candidates and len(ours) == 1:
        candidates = ours
    if len(candidates) != 1 or recipient in ours:
        raise HTTPException(400, 'The sending address is ambiguous. Use Copy and review it in your mailbox.')
    if not db.query(ZohoToken.id).filter_by(account_id=draft.account_id).first():
        raise HTTPException(400, 'Connect this Zoho mailbox before sending.')
    subject = emails[-1].subject
    return draft, {'from_address': next(iter(candidates)), 'to_address': recipient,
                   'subject': subject if subject.lower().startswith('re:') else 'Re: ' + subject,
                   'reply_message_id': inbound.message_id}


def send_preview(draft_id):
    with SessionLocal() as db:
        _, plan = _plan(db, draft_id)
        return {**plan, 'undo_seconds': undo_seconds(), 'attachments_supported': False, 'format': 'Plain text'}


def _as_dict(job):
    return {key: getattr(job, key) for key in ['id','draft_id','status','from_address','to_address','subject','text','problem','provider_message_id']} | {
        'due_at': job.due_at.isoformat()+'Z', 'server_now': now().isoformat()+'Z',
        'created_at': job.created_at.isoformat()+'Z'}


def queue_reply(draft_id, text, key, actor, has_attachments=False):
    if not text.strip() or BLANK.search(text):
        raise HTTPException(400, 'Fill every blank before sending a non-empty reply.')
    if has_attachments or ATTACHMENT_PROMISE.search(text):
        raise HTTPException(400, 'Direct reply attachments are not supported yet. Use Approve & Copy and attach the files in your mailbox.')
    with SessionLocal() as db:
        existing = db.query(OutboxJob).filter_by(request_key=key).first()
        if existing:
            if existing.actor != actor or existing.draft_id != draft_id or existing.text != text:
                raise HTTPException(409, 'This approval key has already been used for another reply.')
            return _as_dict(existing)
        draft, plan = _plan(db, draft_id)
        active=db.query(OutboxJob.id).filter(OutboxJob.account_id==draft.account_id,OutboxJob.thread_id==draft.thread_id,OutboxJob.status.in_(['queued','sending','uncertain'])).first()
        if active:
            raise HTTPException(409,'Another approved reply for this conversation is pending or uncertain. Cancel or resolve it before approving another.')
        changed = db.query(ReplyDraftRecord).filter_by(id=draft_id,status='waiting').update({'status':'queued'},synchronize_session=False)
        if not changed:
            raise HTTPException(409, 'This reply was already approved elsewhere.')
        moment = now()
        job = OutboxJob(id=str(uuid4()),request_key=key,draft_id=draft_id,actor=actor,
                        account_id=draft.account_id,thread_id=draft.thread_id,
                        expected_message_id=draft.answers_message_id,**plan,text=text,
                        status='queued',created_at=moment,due_at=moment+timedelta(seconds=undo_seconds()))
        db.add(job)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'This approval was already queued. Reload its status before trying again.')
        # Wake only this company's worker, after its approval commit.
        runtime().outbox_pending.set()
        return _as_dict(job)


def list_jobs(actor):
    with SessionLocal() as db:
        jobs = db.query(
            OutboxJob.id, OutboxJob.draft_id, OutboxJob.status, OutboxJob.finished_at
        ).filter_by(actor=actor).order_by(OutboxJob.created_at.desc()).limit(100)
        latest = {}
        for job in jobs:
            latest.setdefault(job.draft_id,job)
        cutoff = now() - timedelta(seconds=60)
        visible = [job.id for job in latest.values()
                   if job.status in {'queued','sending','failed','uncertain'}
                   or (job.finished_at and job.finished_at > cutoff)]
        if not visible:
            return []
        rows = db.query(OutboxJob).filter(
            OutboxJob.actor == actor, OutboxJob.id.in_(visible)
        ).order_by(OutboxJob.created_at.desc())
        return [_as_dict(job) for job in rows]


def _restored_status(db,job):
    newest=db.query(ReplyDraftRecord.id).filter_by(account_id=job.account_id,thread_id=job.thread_id).order_by(ReplyDraftRecord.id.desc()).first()
    return 'waiting' if newest and newest.id==job.draft_id else 'superseded'


def cancel_job(job_id, actor):
    with SessionLocal() as db:
        job = db.get(OutboxJob,job_id)
        if not job or job.actor != actor:
            raise HTTPException(404,'Queued reply not found.')
        if job.status == 'cancelled':
            return _as_dict(job)
        changed = db.query(OutboxJob).filter_by(id=job_id,actor=actor,status='queued').update({'status':'cancelled','finished_at':now()},synchronize_session=False)
        if not changed:
            raise HTTPException(409,'Sending has already started. This reply can no longer be undone.')
        db.query(ReplyDraftRecord).filter_by(id=job.draft_id,status='queued').update({'status':_restored_status(db,job)})
        db.commit();db.refresh(job)
        return _as_dict(job)


def resolve_job(job_id,actor,outcome):
    with SessionLocal() as db:
        job = db.get(OutboxJob,job_id)
        if not job or job.actor != actor or job.status != 'uncertain':
            raise HTTPException(409,'Only an uncertain delivery can be resolved here.')
        job.status = 'sent' if outcome == 'sent' else 'cancelled'
        job.finished_at = now()
        job.problem = 'Delivery status confirmed by the person after checking Zoho.'
        db.query(ReplyDraftRecord).filter_by(id=job.draft_id,status='send_unknown').update({
            'status':'sent' if outcome=='sent' else _restored_status(db,job),
            'final_reply':job.text if outcome=='sent' else None,
            'handled_at':now() if outcome=='sent' else None})
        db.commit()
        return _as_dict(job)


class DeliveryRejected(Exception):
    pass


async def deliver(job):
    """Called only after the database claim at/after due_at. No retries."""
    try:
        token = await get_valid_access_token(job.account_id)
    except Exception:
        raise DeliveryRejected('The mailbox token could not be refreshed. Reconnect Zoho before approving again.')
    base = f'{settings.ZOHO_API_BASE_URL}/api/accounts/{job.account_id}'
    headers = {'Authorization':f'Zoho-oauthtoken {token}'}
    async with httpx.AsyncClient(timeout=30) as client:
        # Verify the From address belongs to the actual authorized account.
        account = await client.get(base,headers=headers)
        if account.status_code != 200:
            raise DeliveryRejected('Could not verify the sending mailbox. Reconnect Zoho before approving again.')
        try:
            data = account.json().get('data',{})
        except Exception:
            raise DeliveryRejected('The sending mailbox could not be verified. No reply was submitted.')
        if data.get('primaryEmailAddress','').lower() != job.from_address:
            raise DeliveryRejected('The selected From address is not this mailbox’s primary address. Use Copy to send from an alias.')
        response = await client.post(base+'/messages/'+job.reply_message_id,headers=headers,json={
            'fromAddress':job.from_address,'toAddress':job.to_address,'subject':job.subject,
            'content':job.text,'mailFormat':'plaintext','encoding':'UTF-8','action':'reply','askReceipt':'no'})
        if 400 <= response.status_code < 500:
            raise DeliveryRejected('Zoho rejected this send. Check mailbox permissions and reconnect to grant send access.')
        response.raise_for_status()
        result = response.json()
        code = result.get('status',{}).get('code')
        if isinstance(code,int) and 400 <= code < 500:
            raise DeliveryRejected('Zoho rejected this reply. Check your mailbox before approving again.')
        if code != 200:
            raise RuntimeError('No unambiguous delivery confirmation')
        data = result.get('data',{})
        message_id = data.get('messageId') if isinstance(data,dict) else None
        if not message_id:
            raise RuntimeError('No delivery receipt ID')
        return str(message_id)


def _finish(job_id,state,problem=None,provider_id=None):
    with SessionLocal() as db:
        job = db.get(OutboxJob,job_id)
        if not job or job.status != 'sending':
            return
        job.status=state;job.finished_at=now();job.problem=problem;job.provider_message_id=provider_id
        values={'status':'sent' if state=='sent' else 'send_unknown' if state=='uncertain' else _restored_status(db,job)}
        if state=='sent':values.update(final_reply=job.text,handled_at=now())
        db.query(ReplyDraftRecord).filter_by(id=job.draft_id,status='queued').update(values)
        db.commit()


async def process_due_jobs():
    moment = now()
    with SessionLocal() as db:
        active = db.query(
            OutboxJob.id, OutboxJob.status, OutboxJob.due_at, OutboxJob.attempted_at
        ).filter(OutboxJob.status.in_(('sending', 'queued'))).all()
    stale = [row.id for row in active if row.status == 'sending' and row.attempted_at
             and row.attempted_at < moment - timedelta(minutes=2)]
    for job_id in stale:
        _finish(job_id,'uncertain','Delivery confirmation was interrupted. Check Zoho Sent before resolving; no automatic retry will be made.')
    ids = [row.id for row in active if row.status == 'queued' and row.due_at <= moment]
    for job_id in ids:
        with SessionLocal() as db:
            claimed=db.query(OutboxJob).filter(OutboxJob.id==job_id,OutboxJob.status=='queued',OutboxJob.due_at<=now()).update({'status':'sending','attempted_at':now()},synchronize_session=False)
            db.commit()
            if not claimed:continue
            job=db.get(OutboxJob,job_id)
            draft=db.get(ReplyDraftRecord,job.draft_id)
            latest=db.query(Email.message_id).filter_by(account_id=job.account_id,thread_id=job.thread_id).order_by(Email.received_at.desc(),Email.id.desc()).first()
            valid=draft and draft.status=='queued' and latest and latest.message_id==job.expected_message_id
            late=now()-job.due_at>timedelta(seconds=60)
            db.expunge(job)
        if not valid or late or get_active_member(job.actor) is None:
            _finish(job.id,'failed','The conversation or account changed, or the send window was missed. Review and approve again.')
            continue
        try:
            receipt=await deliver(job)
        except DeliveryRejected as error:
            _finish(job.id,'failed',str(error))
        except Exception:
            _finish(job.id,'uncertain','Delivery could not be confirmed. Check Zoho Sent before resolving this reply. It will not be retried automatically.')
        else:
            _finish(job.id,'sent',provider_id=receipt)
    return bool(active)


def recover_interrupted_jobs():
    """Never deliver an old approval unexpectedly when a process restarts."""
    with SessionLocal() as db:
        for job in db.query(OutboxJob).filter(OutboxJob.status.in_(['queued','sending'])).all():
            uncertain=job.status=='sending'
            job.status='uncertain' if uncertain else 'cancelled';job.finished_at=now()
            job.problem='The server restarted. Check Zoho Sent before resolving.' if uncertain else 'The server restarted before sending. Review and approve again.'
            db.query(ReplyDraftRecord).filter_by(id=job.draft_id,status='queued').update({'status':'send_unknown' if uncertain else _restored_status(db,job)})
        db.commit()


async def run_outbox_forever():
    runtime().outbox_pending.set()  # Check once at startup, even before a local approval.
    while True:
        if runtime().outbox_pending.is_set():
            # Clear before the read so an approval arriving during it is retained.
            runtime().outbox_pending.clear()
            try:
                if await process_due_jobs():
                    runtime().outbox_pending.set()
            except Exception as error:
                # A database failure leaves the claim in place; never retry the send.
                runtime().outbox_pending.set()
                logger.error('Outbox processing interrupted (%s); existing claims will not be resent',type(error).__name__)
                await asyncio.sleep(4.5)
        await asyncio.sleep(.5)
