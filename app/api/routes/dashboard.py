"""Dashboard counts for the home screen (Phase 6). IDs and counts only; sections depend on the role."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.api.deps import Ctx, require
from app.auth.errors import Actor
from app.services.reports import dashboard

router = APIRouter(prefix="/api")


@router.get("/dashboard")
def get_dashboard(ctx: Ctx, actor: Annotated[Actor, Depends(require("records.view"))]) -> dict[str, Any]:
    return dashboard.view(ctx, actor)
