from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.services import outbox_service as outbox

router=APIRouter()


def actor(request):
    email=getattr(request.state,'email',None)
    if not email:raise HTTPException(401,'Please sign in')
    return email


class Approval(BaseModel):
    text: str=Field(min_length=1,max_length=20000)
    request_key: UUID
    has_attachments: bool=False


class Confirmation(BaseModel):
    confirm: bool


class Resolution(BaseModel):
    outcome: Literal['sent','not_sent']


@router.get('/api/drafts/{draft_id}/send-preview')
def preview(draft_id:int,request:Request):
    actor(request)
    return outbox.send_preview(draft_id)


@router.post('/api/drafts/{draft_id}/queue-send')
def approve(draft_id:int,body:Approval,request:Request):
    return outbox.queue_reply(draft_id,body.text,str(body.request_key),actor(request),body.has_attachments)


@router.get('/api/outbox')
def jobs(request:Request):
    return outbox.list_jobs(actor(request))


@router.post('/api/outbox/{job_id}/undo')
def undo(job_id:str,body:Confirmation,request:Request):
    if not body.confirm:raise HTTPException(400,'Undo must be confirmed')
    return outbox.cancel_job(job_id,actor(request))


@router.post('/api/outbox/{job_id}/resolve')
def resolve(job_id:str,body:Resolution,request:Request):
    return outbox.resolve_job(job_id,actor(request),body.outcome)
