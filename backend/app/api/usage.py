"""Owner-only workspace reporting, separate from the inbox list queries."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from app.api.auth import scoped_page
from app.core.workspace import PRIMARY, current

from app.services.neon_usage import project_usage
from app.services.usage_service import can_view_usage, workspace_usage


def require_owner(request: Request):
    if not can_view_usage(request.state.email, request.state.role):
        raise HTTPException(status_code=403, detail="Workspace owner access required")


router = APIRouter(dependencies=[Depends(require_owner)])


@router.get("/usage")
def usage_page(request: Request):
    return scoped_page(Path(__file__).parent.parent / "static" / "usage.html", request)


@router.get("/api/usage/alerts")
def usage_alerts():
    return project_usage() if current().id == PRIMARY else {"state": "private"}


@router.get("/api/usage")
def usage_report():
    return {**workspace_usage(), "neon": usage_alerts(), "workspace": current().name}
