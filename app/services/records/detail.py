"""Record detail and preview for a finalised record (SPEC §3.2, §5.1, §5.4). TR-QA-02, TR-WDR-03.

The detail carries every version, the image rows of the latest finalised version, the redacted report and
``record.json`` as written in ``output/records/<rid>``, plus a **consistency badge**: C1-C8 re-run on that
folder at the moment of the request, so a file changed or removed after finalisation shows red. Withdrawn
records have no output folder; their badge is ``withdrawn`` and no folder content is served.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.auth.errors import Actor, not_found
from app.deid.qa.c_checks import check_consistency, status
from app.deid.types import Finding, PendingRecord
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.records.query import get_record
from app.store.repos import records as recs

RECORD_ID_LEN = 13


def _latest_row(detail: dict[str, Any]) -> dict[str, Any] | None:
    ver = detail["finalised_version"]
    rows = [v["row"] for v in detail["versions"] if v["version"] == ver and v["finalised_at"]]
    return rows[0] if rows else None


def image_rows(images: list[dict[str, Any]], row: dict[str, Any]) -> list[dict[str, Any]]:
    """The newest image row per image_id, in the order of the record's ``image_ids``."""
    latest: dict[str, dict[str, Any]] = {}
    for img in images:
        if img["record_version"] <= row["record_version"]:
            prev = latest.get(img["image_id"])
            if prev is None or img["record_version"] >= prev["record_version"]:
                latest[img["image_id"]] = img
    return [latest[i] for i in row["image_ids"] if i in latest]


def _findings(
    ctx: ServiceContext,
    folder: Path,
    row: dict[str, Any],
    images: list[dict[str, Any]],
    c7: dict[str, str] | None = None,
) -> list[Finding]:
    rid = row["record_id"]
    if not folder.is_dir():
        return [Finding("C1", "record folder is missing from the output folder")]
    with ctx.db.session() as s:
        record = recs.get_record(s, rid)
        study_key = record.study_key if record else ""
        index = recs.c7_index(s) if c7 is None else c7
    rec = PendingRecord("awaiting_review", rid, row["patient_code"], study_key, folder, row, images)
    return check_consistency(folder, rec, index)


def badge(
    ctx: ServiceContext,
    row: dict[str, Any],
    images: list[dict[str, Any]],
    c7: dict[str, str] | None = None,
) -> dict[str, Any]:
    """C1-C8 re-run on the record folder now. ``c7``: the C7 index, when the caller checks many records
    (it reads every finalised record and image, so build it once per batch, not once per record)."""
    folder = ctx.paths.records_dir / row["record_id"]
    findings = _findings(ctx, folder, row, images, c7)
    checks = status(findings, bool(row["report"]["present"]))
    for f in findings:  # a finding outside the listed checks (e.g. C4 with no report) still counts
        checks[f.check] = "fail"
    return {
        "status": "red" if findings else "green",
        "checks": checks,
        "findings": [{"check": f.check, "message": f.message} for f in findings],
    }


def _read_text(path: Path) -> str | None:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None


def _parse(raw: str | None) -> Any:
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None  # a damaged record.json: the badge shows C8 red


def record_detail(ctx: ServiceContext, actor: Actor, record_id: str) -> dict[str, Any]:
    access.check(ctx, actor, "records.view", "records.detail")
    detail = get_record(ctx, record_id) if len(record_id or "") == RECORD_ID_LEN else None
    row = _latest_row(detail) if detail else None
    if detail is None or row is None:
        raise not_found("No such finalised record.")
    images = image_rows(detail.pop("images"), row)
    detail["versions"] = [v for v in detail["versions"] if v["finalised_at"]]
    detail["images"] = images
    if detail["state"] == "withdrawn":
        detail.update(report_text=None, record_json=None, preview_url=None)
        detail["badge"] = {"status": "withdrawn", "checks": {}, "findings": []}
        return detail
    folder = ctx.paths.records_dir / record_id
    raw = _read_text(folder / "record.json")
    detail["report_text"] = (
        _read_text(folder / f"{record_id}_report.txt") if row["report"]["present"] else None
    )
    detail["record_json"] = _parse(raw)
    detail["preview_url"] = f"/api/records/{record_id}/preview.png"
    detail["badge"] = badge(ctx, row, images)
    return detail


def preview_png(ctx: ServiceContext, actor: Actor, record_id: str) -> bytes:
    access.check(ctx, actor, "records.view", "records.preview")
    with ctx.db.session() as s:
        record = recs.get_record(s, record_id)
        finalised = (
            record is not None and record.finalised_version is not None and record.state != "withdrawn"
        )
    path = ctx.paths.records_dir / record_id / f"{record_id}_preview.png"
    if not finalised or not path.is_file():
        raise not_found("No preview.")
    return path.read_bytes()
