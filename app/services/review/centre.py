"""The Custodian's decision on a face-near MR (rules 1.3, D-068). TR-ELIG-07, TR-REV-02.

Head-region CT/MR is processed without defacing. MR of the face-near regions (neck, sinus, PNS, TMJ, dental,
mandible, maxilla) gets review flag CENTRE_DECISION and waits for the Custodian, who confirms with their
password and either:

- ``accept``: the record stays ``awaiting_review`` and a reviewer may now approve it
  (``record.centre_accepted``);
- ``exclude``: the record becomes ``excluded`` with reason ``CENTRE_DECISION`` (``record.excluded``) and its
  work copy is deleted at once, as for a reviewer's ethics exclusion.

A note is required for both. Release is still gated: a face-in-scan record passes G9 only when the approval
lists the face ``ec_amendment_ref``.
"""

from __future__ import annotations

import json
import shutil
from typing import Any

from app.auth.errors import Actor, AppError, not_found
from app.deid.eligibility.rules import CENTRE_DECISION
from app.deid.types import DeidError
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.services.records import approve
from app.store import audit
from app.store.repos import records as recs

PERMISSION = "records.centre_decide"
DECISIONS = ("accept", "exclude")
EXCLUDE_REASON = "CENTRE_DECISION"
NOTE_MAX = 2000


def _note(note: str | None) -> str:
    text = (note or "").strip()
    if not text:
        raise AppError(422, "note_required", "A note is required for the centre's decision.")
    if len(text) > NOTE_MAX:
        raise AppError(422, "note_too_long", f"The note is limited to {NOTE_MAX} characters.")
    return text


def _check_open(ctx: ServiceContext, record_id: str, version: int) -> None:
    with ctx.db.session() as s:
        record = recs.get_record(s, record_id)
        ver = recs.get_version(s, record_id, record.latest_version) if record else None
        if ver is None or ver.finalised_at is not None:
            raise not_found("No such pending record.")
        if version != ver.version:
            raise AppError(409, "stale_version", f"The pending version is now {ver.version}; reload.")
        if CENTRE_DECISION not in json.loads(ver.review_flags_json or "[]"):
            raise AppError(409, "no_centre_decision", "This record does not need the centre's decision.")
        if ver.state != "awaiting_review" or ver.centre_decision is not None:
            raise AppError(409, "centre_decided", "The centre's decision is already recorded.")


def _accept(ctx: ServiceContext, actor: Actor, record_id: str, version: int, note: str) -> None:
    with ctx.db.transaction() as s:
        ver = recs.get_version(s, record_id, version)
        assert ver is not None
        ver.centre_decision, ver.centre_decided_by = "accepted", actor.user_id
        ver.centre_decided_at = now_iso()
        details = {"version": version, "note": note}
        audit.append_event(s, "record.centre_accepted", "record", record_id, details, actor.user_id)


def centre_decide(
    ctx: ServiceContext,
    actor: Actor,
    record_id: str,
    version: int,
    decision: str,
    note: str | None,
    password: str | None,
) -> dict[str, Any]:
    access.check(ctx, actor, PERMISSION, "records.centre_decision")
    if decision not in DECISIONS:
        raise AppError(422, "decision", "decision must be accept or exclude.")
    text = _note(note)
    _check_open(ctx, record_id, version)
    access.confirm_password(ctx, actor, password, PERMISSION, "records.centre_decision")
    if decision == "accept":
        _accept(ctx, actor, record_id, version, text)
        return {"status": "accepted", "record_id": record_id, "version": version}
    try:
        approve.record_decision(ctx, record_id, version, actor.user_id, "excluded", reason=EXCLUDE_REASON,
                                note=text)  # fmt: skip
    except DeidError as exc:
        raise AppError(409, "review", str(exc)) from None
    shutil.rmtree(ctx.paths.pending_root / record_id, ignore_errors=True)
    return {"status": "excluded", "record_id": record_id, "version": version, "reason_code": EXCLUDE_REASON}
