"""Compare with the original: OHIF local-file mode for Reviewer and Custodian (owner, D-072). TR-REV-05.

The owner accepted that original identifiers appear on screen for this check (a decision against the
default of CLAUDE.md non-negotiable 1, recorded in D-072). The server never reads or sends an original:
``open_original`` gives a link to OHIF's ``/localbasic`` page, where the reviewer picks the original files
from the job's input folder and the browser reads them on this computer (they go straight into the viewer).
The response names that folder (as the job folder screens already do for these roles, D-036) so the
reviewer can find it. For an upload job there is no folder: the reviewer picks the original from wherever it
was uploaded from (D-074). Every opening is audited with the record ID and version only.
"""

from __future__ import annotations

from pathlib import Path

from app.auth.errors import Actor, AppError, not_found
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.jobs import secure_files
from app.services.jobs.run import ROOT_KEY, input_location
from app.services.records import viewer
from app.store import audit
from app.store.models.jobs import JobStudy
from app.store.models.records import RecordVersion
from app.store.repos import jobs as jobs_repo


def _source(ctx: ServiceContext, record_id: str) -> tuple[Path | None, int]:
    """The folder holding the original files of the record's latest version (pending or approved), and
    that version. None for an upload job: its staged copy is deleted when the job ends, so the reviewer
    picks the original from wherever it was uploaded from (D-074)."""
    with ctx.db.session() as s:
        q = s.query(RecordVersion).filter_by(record_id=record_id)
        ver = q.order_by(RecordVersion.version.desc()).first()
        job = jobs_repo.get_job(s, ver.job_id) if ver and ver.job_id else None
        if ver is None or job is None:
            raise not_found("No such record.")
        version = ver.version
        study = s.query(JobStudy).filter_by(job_id=job.job_id, record_id=record_id).first()
        job_id, kind = job.job_id, job.source_kind
        key, spans = (study.folder_key, study.spans_folders) if study else (ROOT_KEY, True)
    if kind == "upload":
        return None, version
    folder, _root = input_location(ctx, job_id, kind)
    name = secure_files.read_folders(ctx, job_id).get(key)
    target = folder / name if name and key != ROOT_KEY and not spans else folder
    if not target.is_dir():
        raise AppError(409, "input_missing", "The original folder is no longer available.")
    return target, version


def open_original(ctx: ServiceContext, actor: Actor, record_id: str) -> dict[str, str | None]:
    """A link to OHIF's local-file page and the folder holding the record's original files."""
    access.check(ctx, actor, "pending.view_original", "pending.original")
    viewer.require_installed()
    folder, version = _source(ctx, record_id)
    token = viewer.issue(record_id, version, kind="original")
    with ctx.db.transaction() as s:
        details = {"version": version, "source": "folder" if folder else "upload"}
        audit.append_event(s, "record.original_viewed", "record", record_id, details, actor.user_id)
    return {
        "url": f"{viewer.viewer_origin(ctx)}/localbasic?t={token}",
        "folder": str(folder) if folder else None,
    }


def allowed(token: str | None) -> bool:
    """True when ``token`` is a live original-comparison link (the viewer server's local-file pages)."""
    if not token:
        return False
    try:
        viewer.grant_for(token, ("original",))
    except AppError:
        return False
    return True
