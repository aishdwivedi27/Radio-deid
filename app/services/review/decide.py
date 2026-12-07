"""Approve (then finalise), reject or exclude one pending record (SPEC §4, §5.3, §6.3). TR-REV-01..06,
TR-QA-02, TR-ROLE-04.

Approve: permission and separation of duties (``approve.guard``), the latest pending version must be the one
the reviewer saw (``version``) and ``awaiting_review`` (``auto_qa_failed`` can never be approved), every
required checkbox ticked, a note when a review flag is present, and for A7-I every new image of the version
opened at full size by this reviewer (the A7-I flag is per record, so every image is checked). Then
``record.approved`` and ``finalise`` (C1-C8 re-check, cohort cap, append, ``record.finalised``). A held
record (cap or flag) goes back to ``awaiting_review`` with the message.

Reject (quality reason) moves the work copy to ``work/rejected/<record_id>/v<n>/``, kept for the retention
period; Exclude (ethics reason) deletes the work copy at once. Neither appends a row.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.auth.errors import Actor, AppError, not_found
from app.deid.eligibility.rules import CENTRE_DECISION
from app.deid.record.finalrow import finding_codes
from app.deid.review import checks as rules
from app.deid.types import DeidError
from app.services.context import ServiceContext
from app.services.records import approve, pending
from app.services.records.finalise import finalise
from app.store.output.folder import move_folder
from app.store.repos import records as recs

REJECT_REASONS = ("burned_in_text_visible", "identifier_in_report", "wrong_report_matched", "image_quality",
                  "non_diagnostic", "other")  # fmt: skip
EXCLUDE_REASONS = ("MEDICO_LEGAL", "SENSITIVE_REFERRAL", "STAFF_VIP_RECOGNISED", "PREGNANCY_VISIBLE",
                   "FACE_VISIBLE", "OTHER")  # fmt: skip
NOTE_MAX = 2000
CENTRE_WAIT = "Face-near MR: the Custodian must accept this record before it can be approved (rules 1.3)."


@dataclass(frozen=True)
class Waiting:
    record_id: str
    version: int
    state: str
    row: dict[str, Any]
    flags: list[str]
    new_images: list[str]  # the version's pending (new) images
    centre_decision: str | None = None  # "accepted" once the Custodian has accepted a face-near MR (D-068)


def waiting(ctx: ServiceContext, record_id: str) -> Waiting:
    with ctx.db.session() as s:
        record = recs.get_record(s, record_id) if pending.RECORD_ID.match(record_id or "") else None
        ver = recs.get_version(s, record_id, record.latest_version) if record else None
        if ver is None or ver.finalised_at is not None or ver.state not in ("awaiting_review", "approved",
                                                                              "auto_qa_failed"):  # fmt: skip
            raise not_found("No such pending record.")
        new = [i.image_id for i in recs.images(s, record_id, recs.PENDING)]
        return Waiting(record_id, ver.version, ver.state, json.loads(ver.row_json),
                       json.loads(ver.review_flags_json or "[]"), new, ver.centre_decision)  # fmt: skip


def _current(ctx: ServiceContext, actor: Actor, record_id: str, version: int) -> Waiting:
    w = waiting(ctx, record_id)
    approve.guard(ctx, actor, record_id, w.version)
    if version != w.version:
        raise AppError(409, "stale_version", f"The pending version is now {w.version}; reload the record.")
    if w.state == "auto_qa_failed":
        raise AppError(409, "auto_qa_failed", "Auto-QA failed: this record cannot be approved or overridden.")
    return w


def _note(note: str | None) -> str | None:
    text = (note or "").strip()
    if len(text) > NOTE_MAX:
        raise AppError(422, "note_too_long", f"The note is limited to {NOTE_MAX} characters.")
    return text or None


def _check_requirements(ctx: ServiceContext, actor: Actor, w: Waiting, ticked: Mapping[str, bool],
                        note: str | None) -> None:  # fmt: skip
    if CENTRE_DECISION in w.flags and w.centre_decision != "accepted":
        raise AppError(409, "centre_decision_required", CENTRE_WAIT)
    req = rules.requirements(w.row, w.flags)
    missing = rules.missing(req, ticked, note)
    if missing:
        raise AppError(422, "checks_required", "Required: " + ", ".join(missing) + ".")
    if req.full_view_required:
        with ctx.db.session() as s:
            seen = recs.viewed(s, w.record_id, w.version, actor.user_id)
        unseen = [i for i in w.new_images if i not in seen]
        if unseen:
            raise AppError(422, "full_view_required", "Open every image at full size: " + ", ".join(unseen))


def approve_record(
    ctx: ServiceContext,
    actor: Actor,
    record_id: str,
    version: int,
    finding_category: str | None,
    ticked: Mapping[str, bool],
    note: str | None = None,
) -> dict[str, Any]:
    w = _current(ctx, actor, record_id, version)
    note = _note(note)
    finding_category = finding_category or ""  # optional: '' = not tagged (owner, D-069)
    if finding_category and finding_category not in finding_codes():
        raise AppError(422, "finding_category", "Choose a finding category from finding_categories.json.")
    _check_requirements(ctx, actor, w, ticked, note)
    if w.state == "awaiting_review":  # "approved" = an earlier approval whose finalise did not complete
        try:
            approve.record_decision(ctx, record_id, version, actor.user_id, "approved", finding_category,
                                    note=note, checks=dict(ticked))  # fmt: skip
        except DeidError as exc:
            raise AppError(409, "review", str(exc)) from None
    res = finalise(ctx, record_id, version, actor.user_id, finding_category)
    if res.status == "auto_qa_failed":
        raise AppError(409, "auto_qa_failed", "Consistency checks failed: " + "; ".join(res.findings))
    if res.status == "held":
        raise AppError(409, "held", res.message)
    if res.status == "already_finalised":
        raise AppError(409, "already_finalised", "This version is already finalised.")
    assert res.record_row is not None
    return {"status": "finalised", "record_id": record_id, "version": version,
            "appended": pending.append_preview(res.record_row, res.image_rows)}  # fmt: skip


def _decide(ctx: ServiceContext, actor: Actor, record_id: str, version: int, decision: str, reason: str,
            note: str | None) -> Waiting:  # fmt: skip
    w = waiting(ctx, record_id)
    approve.guard(ctx, actor, record_id, w.version)
    if version != w.version:
        raise AppError(409, "stale_version", f"The pending version is now {w.version}; reload the record.")
    if w.state != "awaiting_review":
        raise AppError(409, "review", f"A record in state {w.state} cannot be {decision}.")
    try:
        approve.record_decision(ctx, record_id, version, actor.user_id, decision, reason=reason, note=note)
    except DeidError as exc:
        raise AppError(409, "review", str(exc)) from None
    return w


def reject_record(ctx: ServiceContext, actor: Actor, record_id: str, version: int, reason_code: str,
                  note: str | None) -> dict[str, Any]:  # fmt: skip
    note = _note(note)
    if reason_code not in REJECT_REASONS:
        raise AppError(422, "reason_code", "reason_code must be one of: " + ", ".join(REJECT_REASONS))
    if reason_code == "other" and not note:
        raise AppError(422, "note_required", "A note is required for reason 'other'.")
    _decide(ctx, actor, record_id, version, "rejected", reason_code, note)
    src = ctx.paths.pending_root / record_id
    if src.is_dir():
        move_folder(src, ctx.paths.rejected_root / record_id / f"v{version}")
    return {"status": "rejected", "record_id": record_id, "version": version, "reason_code": reason_code}


def exclude_record(ctx: ServiceContext, actor: Actor, record_id: str, version: int, reason_code: str,
                   note: str | None) -> dict[str, Any]:  # fmt: skip
    note = _note(note)
    if reason_code not in EXCLUDE_REASONS:
        raise AppError(422, "reason_code", "reason_code must be one of: " + ", ".join(EXCLUDE_REASONS))
    if reason_code == "OTHER" and not note:
        raise AppError(422, "note_required", "A note is required for reason OTHER.")
    _decide(ctx, actor, record_id, version, "excluded", reason_code, note)
    shutil.rmtree(ctx.paths.pending_root / record_id, ignore_errors=True)
    return {"status": "excluded", "record_id": record_id, "version": version, "reason_code": reason_code}
