"""Pending records (review queue) and the review actions (SPEC §2, §4, §6.3). TR-REV-01..06.

Reads show de-identified content only: rows, redacted report, findings, and PNGs rendered from the pending
DICOM files. Approve / reject / exclude / approve-batch need ``records.review`` (Admin, Reviewer) and keep
separation of duties; operators cannot approve. The centre's decision on a face-near MR needs
``records.centre_decide`` (Custodian, password re-entry; rules 1.3, D-068).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import Ctx, require
from app.auth.errors import Actor
from app.services.records import original, pending, viewer
from app.services.review import batch, centre, decide, options

router = APIRouter(prefix="/api/pending")
RecordId = Annotated[str, Path(pattern=r"^S[0-9A-F]{12}$")]
ImageId = Annotated[str, Path(pattern=r"^S[0-9A-F]{12}-\d{4}-\d{6}(-[a-z])?$")]
Review = Annotated[Actor, Depends(require("records.review"))]


class Approve(BaseModel):
    version: int
    finding_category: str = ""  # optional (D-069)
    checks: dict[str, bool] = {}
    note: str | None = None


class Decision(BaseModel):
    version: int
    reason_code: str
    note: str | None = None


class CentreDecision(BaseModel):
    version: int
    decision: str
    note: str | None = None
    password: str | None = None


class Batch(BaseModel):
    record_ids: list[str] = Field(min_length=1)
    finding_category: str | None = None
    checks: dict[str, bool] = {}
    note: str | None = None


@router.get("")
def list_pending(
    ctx: Ctx,
    actor: Annotated[Actor, Depends(require("pending.view"))],
    state: str | None = None,
    job_id: str | None = None,
) -> list[dict[str, Any]]:
    return pending.list_pending(ctx, actor, state, job_id)


@router.get("/options")
def review_options(ctx: Ctx, actor: Annotated[Actor, Depends(require("pending.view"))]) -> dict[str, Any]:
    return options.review_options(ctx, actor)


@router.post("/approve-batch")
def approve_batch(body: Batch, ctx: Ctx, actor: Review) -> dict[str, Any]:
    return batch.approve_batch(ctx, actor, body.record_ids, body.finding_category, body.checks, body.note)


@router.get("/{record_id}")
def get_pending(
    record_id: RecordId, ctx: Ctx, actor: Annotated[Actor, Depends(require("pending.view"))]
) -> dict[str, Any]:
    return pending.get_pending(ctx, actor, record_id)


@router.post("/{record_id}/approve")
def approve(record_id: RecordId, body: Approve, ctx: Ctx, actor: Review) -> dict[str, Any]:
    return decide.approve_record(
        ctx, actor, record_id, body.version, body.finding_category, body.checks, body.note
    )


@router.post("/{record_id}/reject")
def reject(record_id: RecordId, body: Decision, ctx: Ctx, actor: Review) -> dict[str, Any]:
    return decide.reject_record(ctx, actor, record_id, body.version, body.reason_code, body.note)


@router.post("/{record_id}/exclude")
def exclude(record_id: RecordId, body: Decision, ctx: Ctx, actor: Review) -> dict[str, Any]:
    return decide.exclude_record(ctx, actor, record_id, body.version, body.reason_code, body.note)


@router.post("/{record_id}/centre-decision")
def centre_decision(
    record_id: RecordId,
    body: CentreDecision,
    ctx: Ctx,
    actor: Annotated[Actor, Depends(require("records.centre_decide"))],
) -> dict[str, Any]:
    return centre.centre_decide(ctx, actor, record_id, body.version, body.decision, body.note, body.password)


@router.get("/{record_id}/preview.png")
def preview(
    record_id: RecordId, ctx: Ctx, actor: Annotated[Actor, Depends(require("pending.view"))]
) -> Response:
    return Response(pending.preview_png(ctx, actor, record_id), media_type="image/png")


@router.get("/{record_id}/image/{image_id}.png")
def image(
    record_id: RecordId,
    image_id: ImageId,
    ctx: Ctx,
    actor: Annotated[Actor, Depends(require("pending.view"))],
    full: bool = False,
) -> Response:
    return Response(pending.image_png(ctx, actor, record_id, image_id, full), media_type="image/png")


@router.post("/{record_id}/viewer")
def open_viewer(
    record_id: RecordId, ctx: Ctx, actor: Annotated[Actor, Depends(require("pending.view"))]
) -> dict[str, str]:
    """A link to the record in the local OHIF DICOM viewer (D-071)."""
    return viewer.open_viewer(ctx, actor, record_id)


@router.post("/{record_id}/original")
def open_original(
    record_id: RecordId, ctx: Ctx, actor: Annotated[Actor, Depends(require("pending.view_original"))]
) -> dict[str, str | None]:
    """A link to OHIF local-file mode and the folder of the record's original files (D-072)."""
    return original.open_original(ctx, actor, record_id)
