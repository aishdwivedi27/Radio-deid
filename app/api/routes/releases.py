"""Releases, re-identification samples and catalogues, always through the gate (SPEC §13.3-§13.7).
TR-GATE-01..11, TR-REL-01..03, TR-CAT-01..02, TR-REID-01, TR-LIC-03.

``releases.create``: Admin and Reviewer. A failed gate answers 409 with the gate report and writes
nothing. There is no parameter, role or setting that skips a check.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import Ctx, require
from app.auth.errors import Actor
from app.services.release import create, query
from app.services.release.inputs import ReleaseRequest

router = APIRouter(prefix="/api/releases")
ReleaseId = Annotated[str, Path(pattern=r"^R[0-9A-F]{12}$")]
Maker = Annotated[Actor, Depends(require("releases.create"))]


class NewRelease(BaseModel):
    export_type: str
    licensee_id: str = Field(max_length=40)
    record_ids: list[Annotated[str, Field(pattern=r"^S[0-9A-F]{12}$")]] = Field(default=[], max_length=100000)
    filter: dict[str, Any] | None = None
    sample_size: int | None = None
    modality: str | None = Field(default=None, max_length=4)


@router.post("", status_code=201)
def create_release(body: NewRelease, ctx: Ctx, actor: Maker) -> dict[str, Any]:
    req = ReleaseRequest(
        export_type=body.export_type,
        licensee_id=body.licensee_id,
        record_ids=tuple(body.record_ids),
        filter=body.filter,
        sample_size=body.sample_size,
        modality=body.modality,
    )
    return create.create_release(ctx, actor, req)


@router.get("")
def list_releases(ctx: Ctx, actor: Maker) -> list[dict[str, Any]]:
    return query.list_releases(ctx, actor)


@router.get("/{release_id}")
def get_release(release_id: ReleaseId, ctx: Ctx, actor: Maker) -> dict[str, Any]:
    return query.get_release(ctx, actor, release_id)


@router.get("/{release_id}/download")
def download(release_id: ReleaseId, ctx: Ctx, actor: Maker) -> FileResponse:
    path = query.zip_path(ctx, actor, release_id)
    return FileResponse(path, media_type="application/zip", filename=path.name)
