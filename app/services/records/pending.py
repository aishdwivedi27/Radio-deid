"""Pending records for the review queue: read-only, from ``work/pending`` (SPEC §4, §6.3). TR-REV-01,
TR-REV-06.

The detail shows the reviewer exactly what would be appended: the record row and the new image rows as JSON
and as CSV, built with the same column lists and flattening rules as the appenders. Fields filled only at
approval (reviewer, decision, times, finding category, cohort reference) are listed. Images are rendered from
the de-identified pending DICOM files only.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.errors import Actor, not_found
from app.deid.record.columns import IMAGE_COLUMNS, RECORD_COLUMNS
from app.deid.record.flatten import image_csv, record_csv
from app.deid.record.preview import render_png
from app.deid.review import category, checks
from app.services.auth import access
from app.services.auth.settings import sod_enabled
from app.services.context import ServiceContext, now_iso
from app.services.review.mode import review_mode
from app.store.models.records import Record, RecordVersion
from app.store.output.csv_writer import encode_row
from app.store.repos import records as recs
from app.store.repos import settings as cfg

PENDING_STATES = ("awaiting_review", "auto_qa_failed")
FULL_SIZE = 1 << 16  # larger than any image side: thumbnail() never shrinks it
FILLED_AT_APPROVAL = (
    "reviewer_id",
    "decision",
    "decided_at",
    "finalised_at",
    "finding_category",
    "cohort_ref",
)
RECORD_ID = re.compile(r"^S[0-9A-F]{12}$")
IMAGE_ID = re.compile(r"^S[0-9A-F]{12}-\d{4}-\d{6}(-[a-z])?$")


def _latest_pending(s: Any, record_id: str) -> RecordVersion | None:
    if not RECORD_ID.match(record_id or ""):
        return None
    record = recs.get_record(s, record_id)
    if record is None:
        return None
    ver = recs.get_version(s, record_id, record.latest_version)
    if ver is None or ver.finalised_at is not None or ver.state not in PENDING_STATES:
        return None
    return ver


def list_pending(
    ctx: ServiceContext, actor: Actor, state: str | None = None, job_id: str | None = None
) -> list[dict[str, Any]]:
    access.check(ctx, actor, "pending.view", "pending.list")
    out = []
    with ctx.db.session() as s:
        blocked = _blocked_jobs(s, actor)
        q = (
            select(RecordVersion)
            .join(Record, Record.record_id == RecordVersion.record_id)
            .where(RecordVersion.version == Record.latest_version, RecordVersion.finalised_at.is_(None))
            .where(RecordVersion.state.in_(PENDING_STATES))
            .order_by(RecordVersion.created_at, RecordVersion.record_id)
        )
        for ver in s.scalars(q):
            if (state and ver.state != state) or (job_id and ver.job_id != job_id):
                continue
            row = json.loads(ver.row_json)
            out.append(
                {
                    "record_id": ver.record_id,
                    "version": ver.version,
                    "state": ver.state,
                    "job_id": ver.job_id,
                    "modalities": row.get("modalities"),
                    "body_part": row.get("body_part"),
                    "n_images": row.get("n_images"),
                    "report_present": bool((row.get("report") or {}).get("present")),
                    "review_flags": json.loads(ver.review_flags_json or "[]"),
                    "findings_count": len(json.loads(ver.findings_json or "[]")),
                    "created_at": ver.created_at,
                    "self_review_blocked": blocked(ver.job_id),
                }  # fmt: skip
            )
    return out


def _blocked_jobs(s: Session, actor: Actor) -> Callable[[str | None], bool]:
    """True for a job this actor started while separation of duties is on (approve would answer 403)."""
    sod = sod_enabled(s)
    starters: dict[str, str | None] = {}

    def blocked(job_id: str | None) -> bool:
        if not sod or job_id is None:
            return False
        if job_id not in starters:
            starters[job_id] = cfg.job_starter(s, job_id)
        return starters[job_id] == actor.user_id

    return blocked


def _csv_line(values: list[str]) -> str:
    return encode_row(values).decode("utf-8")


def append_preview(row: dict[str, Any], image_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The record row and new image rows exactly as they would be appended, as JSON and CSV."""
    return {
        "record": {
            "json": row,
            "csv_header": _csv_line(list(RECORD_COLUMNS)),
            "csv_row": _csv_line(record_csv(row)),
        },
        "images": {
            "json": image_rows,
            "csv_header": _csv_line(list(IMAGE_COLUMNS)),
            "csv_rows": [_csv_line(image_csv(r)) for r in image_rows],
        },
        "filled_at_approval": list(FILLED_AT_APPROVAL),
    }


def get_pending(ctx: ServiceContext, actor: Actor, record_id: str) -> dict[str, Any]:
    access.check(ctx, actor, "pending.view", "pending.get")
    with ctx.db.session() as s:
        ver = _latest_pending(s, record_id)
        if ver is None:
            raise not_found("No such pending record.")
        row = json.loads(ver.row_json)
        image_rows = [json.loads(i.row_json) for i in recs.images(s, record_id, recs.PENDING)]
        flags, findings = json.loads(ver.review_flags_json or "[]"), json.loads(ver.findings_json or "[]")
        version, state, job_id, hold = ver.version, ver.state, ver.job_id, ver.hold_reason
        centre = {"decision": ver.centre_decision, "decided_at": ver.centre_decided_at}
        mode = review_mode(s)
        self_blocked = _blocked_jobs(s, actor)(job_id)
        viewed = sorted(recs.viewed(s, record_id, version, actor.user_id))
    report = row.get("report") or {}
    folder = ctx.paths.pending_root / record_id
    report_file = folder / f"{record_id}_report.txt"
    text = (
        report_file.read_text(encoding="utf-8") if report.get("present") and report_file.is_file() else None
    )
    banners = ([] if report.get("present") else ["NO_REPORT"]) + (
        ["OCR_REPORT"] if report.get("extraction") == "ocr" else []
    )
    by_id = {r["image_id"]: r for r in image_rows}
    base = f"/api/pending/{record_id}"
    images = [
        {
            "image_id": i,
            "url": f"{base}/image/{i}.png",
            "new": i in by_id,
            "modality": by_id.get(i, {}).get("modality"),
            "ocr_regions": by_id.get(i, {}).get("ocr_regions"),
            "full_url": f"{base}/image/{i}.png?full=1",
        }  # fmt: skip
        for i in row.get("image_ids") or []
    ]
    no_report = checks.no_report(row)
    return {
        "record_id": record_id,
        "version": version,
        "state": state,
        "job_id": job_id,
        "review_flags": flags,
        "findings": findings,
        "banners": banners,
        "no_report": no_report,  # TR-REV-06
        "banner_text": checks.NO_REPORT_BANNER if no_report else None,
        "hold_reason": hold,
        "review_mode": mode,
        "self_review_blocked": self_blocked,  # separation of duties: this reviewer started the job
        "viewed_full": viewed,  # images this reviewer has opened at full size (A7-I)
        "centre_decision": centre,  # rules 1.3 (D-068): set when the Custodian accepted a face-near MR
        "face_in_scan": bool((row.get("qa") or {}).get("face_in_scan")),
        **checks.requirements(row, flags).as_dict(),
        "finding_category_prefill": None if no_report else category.suggest(text),
        "preview_url": f"{base}/preview.png",
        "images": images,
        "report": {
            "present": bool(report.get("present")),
            "text": text,
            "source_format": report.get("source_format"),
            "extraction": report.get("extraction"),
        },  # fmt: skip
        "append_preview": append_preview(row, image_rows),
    }


def preview_png(ctx: ServiceContext, actor: Actor, record_id: str) -> bytes:
    access.check(ctx, actor, "pending.view", "pending.preview")
    with ctx.db.session() as s:
        if _latest_pending(s, record_id) is None:
            raise not_found("No such pending record.")
    path = ctx.paths.pending_root / record_id / f"{record_id}_preview.png"
    if not path.is_file():
        raise not_found("No preview.")
    return path.read_bytes()


def latest_pending_version(ctx: ServiceContext, record_id: str) -> int:
    with ctx.db.session() as s:
        ver = _latest_pending(s, record_id)
        if ver is None:
            raise not_found("No such pending record.")
        return ver.version


def pending_image_ids(ctx: ServiceContext, record_id: str, version: int) -> list[str]:
    """Image IDs of the record's latest pending version, in order; 404 once that version is no longer it."""
    with ctx.db.session() as s:
        ver = _latest_pending(s, record_id)
        if ver is None or ver.version != version:
            raise not_found("This viewer link has expired. Open the viewer again from the review screen.")
        return list(json.loads(ver.row_json).get("image_ids") or [])


def image_path(ctx: ServiceContext, record_id: str, image_id: str) -> tuple[Path, int]:
    """The de-identified pending DICOM file of one image of the latest pending version, and that version."""
    if not IMAGE_ID.match(image_id or "") or not image_id.startswith(f"{record_id}-"):
        raise not_found("No such image.")
    with ctx.db.session() as s:
        ver = _latest_pending(s, record_id)
        ids = set(json.loads(ver.row_json).get("image_ids") or []) if ver else set()
        version = ver.version if ver else 0
    if image_id not in ids:
        raise not_found("No such image.")
    path = ctx.paths.pending_root / record_id / f"{image_id}.dcm"
    if not path.is_file():
        raise not_found("No such image.")
    return path, version


def image_png(ctx: ServiceContext, actor: Actor, record_id: str, image_id: str, full: bool = False) -> bytes:
    """One pending image as PNG (2048 px longest side, or ``full`` = native size). A full-size view is
    recorded per reviewer: the A7-I pixel check needs every masked image opened at full size (TR-REV-05)."""
    access.check(ctx, actor, "pending.view", "pending.image")
    path, version = image_path(ctx, record_id, image_id)
    png = render_png(path, FULL_SIZE if full else 2048)
    if full:
        with ctx.db.transaction() as s:
            recs.add_view(s, record_id, version, image_id, actor.user_id, now_iso())
    return png
