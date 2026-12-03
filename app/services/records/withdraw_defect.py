"""Withdraw a finalised record for a de-identification defect (INCIDENT_RUNBOOK Step 4; D-061). TR-WDR-01..03.

The Custodian alone, password typed again, and only under an **open** breach. The record is withdrawn like
an opt-out (SPEC §13.1): DB first (state, ``withdrawals`` row with reason ``DEFECT``, no list version, the
breach id), then its folder moves to ``app_data/withdrawn/``, then withdrawals.jsonl/.csv are appended. The
next release, catalogue and re-identification sample leave it out (G7). records.jsonl is never rewritten.
No free text is taken: the breach entry holds the description.
"""

from __future__ import annotations

from typing import Any

from app.auth.errors import Actor, AppError, conflict, not_found
from app.deid.record.canonical import json_line
from app.deid.record.validate import validate_row
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.services.records.append import WITHDRAWAL_FILES, append_rows
from app.services.records.withdraw import move_withdrawn_folders
from app.store import audit
from app.store.models.governance import Withdrawal
from app.store.models.records import Record
from app.store.repos import registers as reg

PERMISSION = "records.withdraw"
DEFECT = "DEFECT"


def withdraw_for_defect(
    ctx: ServiceContext, actor: Actor, record_id: str, breach_id: int, password: str | None
) -> dict[str, Any]:
    access.check(ctx, actor, PERMISSION, "records.withdraw")
    access.confirm_password(ctx, actor, password, PERMISSION, "records.withdraw")
    with ctx.db.transaction() as s:
        record = s.get(Record, record_id)
        if record is None or record.finalised_version is None:
            raise not_found("No finalised record with this ID.")
        if record.state == "withdrawn":
            raise conflict("The record is already withdrawn.", "already_withdrawn")
        if record.state != "finalised":
            busy = "A new version of this record is waiting for review. Reject or exclude it first."
            raise conflict(busy, "record_busy")
        breach = reg.get_breach(s, breach_id)
        if breach is None:
            raise AppError(422, "breach_id", "No such breach. Open the breach first.")
        if breach.closed_at is not None:
            raise conflict("The breach is closed. Withdraw under an open breach.", "breach_closed")
        row = {
            "record_id": record_id,
            "patient_code": record.patient_code,
            "reason": DEFECT,
            "list_version": None,
            "withdrawn_at": now_iso(),
        }
        validate_row("withdrawal", row)
        record.state = "withdrawn"
        s.add(
            Withdrawal(
                record_id=record_id,
                patient_code=record.patient_code,
                reason=DEFECT,
                list_version_id=None,
                breach_id=breach_id,
                withdrawn_at=row["withdrawn_at"],
                row_json=json_line(row).decode("utf-8"),
            )
        )
        details = {"reason": DEFECT, "breach": f"BR-{breach_id}", "version": record.finalised_version}
        audit.append_event(s, "record.withdrawn", "record", record_id, details, actor.user_id)
    move_withdrawn_folders(ctx)
    report = append_rows(ctx, files=WITHDRAWAL_FILES)
    return {
        "record_id": record_id,
        "status": "withdrawn",
        "reason": DEFECT,
        "breach": f"BR-{breach_id}",
        "rows_appended": report.appended,
    }
