"""Compare with the original: OHIF local-file mode for Reviewer and Custodian (owner, D-072). TR-REV-05.

The owner accepted that original identifiers appear on screen for this check (a decision against the
default of CLAUDE.md non-negotiable 1, recorded in D-072). The server never reads or sends an original:
``open_original`` gives a link to OHIF's ``/localbasic`` page, where the reviewer picks the original files
from the job's input folder and the browser reads them on this computer (they go straight into the viewer).
The response names that folder (as the job folder screens already do for these roles, D-036) so the
reviewer can find it. Upload jobs have no
original left once the job ends. Every opening is audited with the record ID and version only.
"""

from __future__ import annotations

from pathlib import Path

from app.auth.errors import Actor, AppError, not_found
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.jobs import secure_files
from app.services.jobs.run import ROOT_KEY, input_location
from app.services.records import viewer
from app.services.records.pending import latest_pending_version
from app.store import audit
from app.store.models.jobs import JobStudy
from app.store.models.records import RecordVersion
from app.store.repos import jobs as jobs_repo


def _source(ctx: ServiceContext, record_id: str, version: int) -> Path:
    with ctx.db.session() as s:
        ver = s.query(RecordVersion).filter_by(record_id=record_id, version=version).one_or_none()
        job = jobs_repo.get_job(s, ver.job_id) if ver and ver.job_id else None
        if ver is None or job is None:
            raise not_found("No such pending record.")
        study = s.query(JobStudy).filter_by(job_id=job.job_id, record_id=record_id).first()
        job_id, kind = job.job_id, job.source_kind
        key, spans = (study.folder_key, study.spans_folders) if study else (ROOT_KEY, True)
    if kind == "upload":
        msg = "This study was uploaded; its original files were deleted when the job ended."
        raise AppError(409, "original_gone", msg + " Open the original from where it was uploaded.")
    folder, _root = input_location(ctx, job_id, kind)
    name = secure_files.read_folders(ctx, job_id).get(key)
    target = folder / name if name and key != ROOT_KEY and not spans else folder
    if not target.is_dir():
        raise AppError(409, "input_missing", "The original folder is no longer available.")
    return target


def open_original(ctx: ServiceContext, actor: Actor, record_id: str) -> dict[str, str]:
    """A link to OHIF's local-file page and the folder holding the record's original files."""
    access.check(ctx, actor, "pending.view_original", "pending.original")
    if not viewer.viewer_installed():
        raise AppError(409, "viewer_not_installed", "The DICOM viewer is not installed on this station.")
    version = latest_pending_version(ctx, record_id)
    folder = _source(ctx, record_id, version)
    token = viewer.issue(record_id, version, kind="original")
    with ctx.db.transaction() as s:
        details = {"version": version}
        audit.append_event(s, "record.original_viewed", "record", record_id, details, actor.user_id)
    return {"url": f"{viewer.viewer_origin(ctx)}/localbasic?t={token}", "folder": str(folder)}


def allowed(token: str | None) -> bool:
    """True when ``token`` is a live original-comparison link (the viewer server's local-file pages)."""
    if not token:
        return False
    try:
        viewer.grant_for(token, kind="original")
    except AppError:
        return False
    return True
