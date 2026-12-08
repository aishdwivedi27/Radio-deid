"""Finalised Records list, record detail, preview, downloads and defect withdrawal (SPEC §5.1, §5.4).
TR-REV-01, TR-WDR-03, TR-QA-02, TR-REL-NF-01.

Every role may read (``records.view``). Only de-identified output is served: rows, the redacted report,
``record.json``, the preview PNG and the four append-only files as written. The approved files open in the
local OHIF viewer (D-073); Reviewer and Custodian may also open the original to compare (D-072): the
server gives the OHIF local-file link and the input folder, never an original file.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import Ctx, require
from app.auth.errors import Actor
from app.services.records import browse, detail, downloads, facets, original, viewer, withdraw_defect
from app.services.records.query import RecordFilters

router = APIRouter(prefix="/api")
RecordId = Annotated[str, Path(pattern=r"^S[0-9A-F]{12}$")]
ImageId = Annotated[str, Path(pattern=r"^S[0-9A-F]{12}-\d{4}-\d{6}(-[a-z])?$")]
View = Annotated[Actor, Depends(require("records.view"))]


@router.get("/records")
def list_records(
    ctx: Ctx,
    actor: View,
    modality: str | None = None,
    body_part: str | None = None,
    date_from: Annotated[dt.date | None, Query(alias="from")] = None,
    date_to: Annotated[dt.date | None, Query(alias="to")] = None,
    reviewer: str | None = None,
    has_report: bool | None = None,
    finding_category: str | None = None,
    withdrawn: bool = False,
    q: Annotated[str | None, Query(max_length=13)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> dict[str, Any]:
    filters = RecordFilters(
        modality, body_part, date_from, date_to, reviewer, has_report, finding_category, withdrawn
    )
    return browse.browse(ctx, actor, filters, q, page)


@router.get("/records/filters")
def record_filters(ctx: Ctx, actor: View) -> dict[str, Any]:
    return facets.record_filters(ctx, actor)


@router.get("/records/{record_id}")
def get_record(record_id: RecordId, ctx: Ctx, actor: View) -> dict[str, Any]:
    return detail.record_detail(ctx, actor, record_id)


@router.post("/records/{record_id}/viewer")
def open_viewer(record_id: RecordId, ctx: Ctx, actor: View) -> dict[str, str]:
    """The approved files of the record in the local OHIF viewer (D-073)."""
    return viewer.open_finalised_viewer(ctx, actor, record_id)


@router.post("/records/{record_id}/original")
def open_original(
    record_id: RecordId, ctx: Ctx, actor: Annotated[Actor, Depends(require("pending.view_original"))]
) -> dict[str, str | None]:
    """OHIF local-file mode and the folder of the record's original files (D-072, D-073)."""
    return original.open_original(ctx, actor, record_id)


class DefectWithdrawal(BaseModel):
    breach_id: int = Field(ge=1)
    password: str  # the Custodian's own password, typed again (CR-01)


@router.post("/records/{record_id}/withdraw")
def withdraw(
    record_id: RecordId,
    body: DefectWithdrawal,
    ctx: Ctx,
    actor: Annotated[Actor, Depends(require("records.withdraw"))],
) -> dict[str, Any]:
    """Custodian: withdraw a finalised record for a de-identification defect, under an open breach (D-061)."""
    return withdraw_defect.withdraw_for_defect(ctx, actor, record_id, body.breach_id, body.password)


@router.get("/records/{record_id}/preview.png")
def preview(record_id: RecordId, ctx: Ctx, actor: View) -> Response:
    return Response(detail.preview_png(ctx, actor, record_id), media_type="image/png")


@router.get("/records/{record_id}/image/{image_id}.png")
def image(record_id: RecordId, image_id: ImageId, ctx: Ctx, actor: View, full: bool = False) -> Response:
    return Response(facets.image_png(ctx, actor, record_id, image_id, full), media_type="image/png")


@router.get("/downloads/{kind}.{fmt}")
def download(
    kind: Annotated[str, Path(pattern="^(records|images|withdrawals)$")],
    fmt: Annotated[str, Path(pattern="^(csv|jsonl|json)$")],
    ctx: Ctx,
    actor: View,
) -> StreamingResponse:
    d = downloads.download(ctx, actor, kind, fmt)
    headers = {"Content-Disposition": f'attachment; filename="{d.filename}"', "Cache-Control": "no-store"}
    return StreamingResponse(d.body, media_type=d.media_type, headers=headers)
