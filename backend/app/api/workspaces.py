"""The active company comes from a signed login and a live membership check."""
from pathlib import Path
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.api.auth import require_owner, scoped_page
from app.core.config import settings
from app.core.workspace import PRIMARY, current
from app.repositories import workspace_repository as directory
from app.services.sync_scheduler import connected_accounts


router = APIRouter()


class Company(BaseModel):
    name: str = Field(max_length=100)
    addresses: list[str] = Field(min_length=1, max_length=30)


class Invite(BaseModel):
    email: str = Field(max_length=254)
    role: Literal["owner", "member"] = "member"


def address(raw):
    value = raw.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+", value):
        raise HTTPException(400, "Enter a valid email address.")
    return value


def can_create(request):
    return current().id == PRIMARY and directory.operator(request.state.email)


@router.get("/workspaces")
def workspace_page(request: Request):
    return scoped_page(Path(__file__).parent.parent / "static" / "workspaces.html", request)


@router.get("/api/workspaces")
def list_companies(request: Request):
    uid, email = request.session["user_id"], request.state.email
    result = dict(active=current().id, user_id=uid, email=email, can_create=can_create(request),
                  can_register=settings.public_signup_enabled and not directory.operator(email),
                  companies=[dict(id=s.id, name=s.name, role=directory.role_for(email,s.id,role))
                             for s,role in directory.memberships(uid)])
    if request.state.role == "owner":
        result.update(directory.roster(), addresses=current().addresses, connected=len(connected_accounts()),
                      administrator=directory.operator(email))
    return result


@router.post("/api/workspaces")
async def create_company(body: Company, request: Request):
    if not can_create(request):
        raise HTTPException(403, "Only the site administrator can create companies.")
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(400, "Enter the company name.")
    addresses = sorted({address(a) for a in body.addresses})
    uid = request.session["user_id"]
    for space, _ in await run_in_threadpool(directory.memberships, uid):
        if space.name.casefold() == name.casefold():
            raise HTTPException(409, "Choose a distinct name for this workspace.")
    space = await run_in_threadpool(directory.create_workspace, uid, name, addresses)
    start = getattr(request.app.state, "start_workspace", None)
    if start:
        start(space)
    return {"id": space.id, "name": space.name}


@router.post("/api/workspaces/{key}/switch")
def switch(key: str, request: Request):
    spaces = directory.memberships(request.session["user_id"])
    if not any(space.id == key for space,_ in spaces):
        raise HTTPException(403, "Workspace unavailable.")
    request.session.pop("oauth_state", None)
    request.session.pop("oauth_workspace", None)
    request.session["workspace"] = key
    return {"active": key}


@router.post("/api/workspaces/invitations")
def new_invitation(body: Invite, request: Request):
    require_owner(request)
    email = address(body.email)
    if current().id == PRIMARY and directory.operator(email):
        raise HTTPException(403, "The site administrator must be configured on the server.")
    return {"code": directory.invite(email, body.role)}


@router.delete("/api/workspaces/invitations/{invite_id}")
def revoke(invite_id: str, request: Request):
    require_owner(request)
    directory.revoke(invite_id)
    return {"revoked": True}


@router.delete("/api/workspaces/members/{user_id}")
def remove_member(user_id: int, request: Request):
    require_owner(request)
    directory.remove_member(user_id, request.session["user_id"], admin=directory.operator(request.state.email))
    return {"removed": True}


@router.post("/api/workspaces/handoff")
def handoff(request: Request):
    require_owner(request)
    if not directory.operator(request.state.email):
        raise HTTPException(403, "Only the provisioning administrator can hand off a company.")
    directory.handoff(request.session["user_id"])
    request.session.pop("oauth_state", None)
    request.session.pop("oauth_workspace", None)
    request.session["workspace"] = PRIMARY
    return {"active": PRIMARY}
