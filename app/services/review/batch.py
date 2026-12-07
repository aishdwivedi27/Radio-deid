"""Approve several pending records at once (Phase 5 prompt; SPEC §6.3). TR-REV-01, TR-REV-02.

Each record runs on its own (``decide.approve_record``) and gets its own result, so one failure does not
block the others. The shared checkboxes and note apply to each record's own requirements. With no
``finding_category`` each record's suggestion is used; an image-only record (no suggestion) then fails on its
own. Records with a review flag (A7-I, PREGNANCY_CHECK, AGE_CHECK) are refused here: they are approved one
by one.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from app.auth.errors import Actor, AppError
from app.deid.review import category, checks
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.review import decide

MAX_BATCH = 200
log = logging.getLogger(__name__)


def _report_text(ctx: ServiceContext, w: decide.Waiting) -> str | None:
    path = ctx.paths.pending_root / w.record_id / f"{w.record_id}_report.txt"
    return path.read_text(encoding="utf-8") if not checks.no_report(w.row) and path.is_file() else None


def _one(ctx: ServiceContext, actor: Actor, record_id: str, finding_category: str | None,
         ticked: Mapping[str, bool], note: str | None) -> dict[str, Any]:  # fmt: skip
    w = decide.waiting(ctx, record_id)
    if w.flags:
        raise AppError(409, "flagged_individual", "Records with a review flag are approved one by one.")
    if (w.row.get("qa") or {}).get("face_in_scan"):  # rules 1.3 (D-068): face acknowledged per record
        raise AppError(409, "face_individual", "Head CT/MR not defaced: approved one by one.")
    chosen = finding_category or category.suggest(_report_text(ctx, w))
    if chosen is None:
        raise AppError(422, "finding_category", "No suggested finding category: choose one for this record.")
    out = decide.approve_record(ctx, actor, record_id, w.version, chosen, ticked, note)
    return {"record_id": record_id, "status": out["status"], "version": w.version, "finding_category": chosen}


def approve_batch(
    ctx: ServiceContext,
    actor: Actor,
    record_ids: list[str],
    finding_category: str | None,
    ticked: Mapping[str, bool],
    note: str | None = None,
) -> dict[str, Any]:
    access.check(ctx, actor, "records.review", "records.review_batch")
    if not record_ids or len(record_ids) > MAX_BATCH or len(set(record_ids)) != len(record_ids):
        raise AppError(422, "record_ids", f"Give 1-{MAX_BATCH} distinct record IDs.")
    results = []
    for rid in record_ids:
        try:
            results.append(_one(ctx, actor, rid, finding_category, ticked, note))
        except AppError as exc:
            results.append({"record_id": rid, "status": "failed", "code": exc.code, "message": exc.message})
        except Exception as exc:  # noqa: BLE001 - one record never stops the batch; type name only
            log.warning("batch approval of %s failed (%s)", rid, type(exc).__name__)
            results.append(
                {"record_id": rid, "status": "failed", "code": "error", "message": "Approval failed."}
            )
    done = sum(r["status"] == "finalised" for r in results)
    return {"finalised": done, "failed": len(results) - done, "results": results}
