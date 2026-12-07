"""Ethics approval by attestation, and the cohort cap of older approvals (SPEC §12.1). TR-COH-01..05.

CR-02 (D-065, owner, 7 Dec 2026): the approval letter stays with the centre as a hard copy. The Custodian
ticks that they have read it and that it is held on file, enters only its reference number and approval
date, and confirms with their password (CR-01: ``configure_approval``). Expiry, legal opinion, the opt-out
notice and window, the consent cut-off, the archive start and the cohort cap are the centre's responsibility
outside the app. An approval recorded before CR-02 keeps the values it stored, and the screen, the cap and
the gate still apply them; an attested approval stores none.

Until an approval is active the app is in pre-approval mode (SPEC §4.1, TR-COH-05): releases,
re-identification samples and catalogue exports call ``assert_not_preapproval`` and are refused; no role
can override it.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.auth.errors import Actor, AppError, bad_request
from app.deid.record.finalrow import PRE_APPROVAL_COHORT
from app.deid.types import DeidError, ScreenContext
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.store import audit
from app.store.models.governance import EthicsApproval
from app.store.repos import governance as gov
from app.store.repos import records as recs

CAP_MESSAGE = "Cohort cap reached — EC amendment required."
PREAPPROVAL_BANNER = "Pre-approval mode — synthetic data only."
PREAPPROVAL_REFUSAL = "Releases and exports are disabled until the ethics approval is recorded."
ATTESTATION = (
    "I have read the ethics committee approval letter. The approval is in force and the letter is held "
    "on file at the centre as a hard copy."
)
REF_MAX = 80


@dataclass(frozen=True)
class ApprovalInput:
    approval_ref: str
    approval_date: dt.date
    attested: bool


def record_approval(ctx: ServiceContext, a: ApprovalInput, user_id: str, today: dt.date | None = None) -> int:
    ref = a.approval_ref.strip()
    if not a.attested:
        raise DeidError("tick the declaration that the approval letter is read and held on file")
    if not ref or len(ref) > REF_MAX:
        raise DeidError(f"the approval reference number is needed (at most {REF_MAX} characters)")
    if a.approval_date > (today or dt.date.today()):
        raise DeidError("the approval date cannot be in the future")
    fields = {
        "approval_ref": ref,
        "approval_date": a.approval_date.isoformat(),
        "attested": True,
        "created_by": user_id,
    }
    with ctx.db.transaction() as s:
        approval = gov.add_approval(s, fields, now_iso())
        audit.append_event(
            s, "ethics.config_changed", "ethics_approval", str(approval.id), {"attested": True}, user_id
        )
        return approval.id


def _date(value: str | None) -> dt.date | None:
    return dt.date.fromisoformat(value) if value else None


def screen_context(s: Session) -> ScreenContext:
    """The eligibility screen's view of the DB: approval state, dates and patient flags (codes only)."""
    approval = gov.active_approval(s)
    flags = gov.flags_by_patient(s)
    if approval is None:
        return ScreenContext(approval_active=False, flags=flags)
    return ScreenContext(
        approval_active=True,
        archive_start=_date(approval.archive_start),
        waiver_cutoff=_date(approval.waiver_cutoff),
        flags=flags,
    )


def cohort_ref(s: Session) -> str:
    approval = gov.active_approval(s)
    return approval.approval_ref if approval else PRE_APPROVAL_COHORT


def cap_hold(s: Session, new_study: bool, new_images: int) -> str | None:
    """The hold message if finalising would exceed the cap in its unit (TR-COH-04), else None. With no
    active approval (pre-approval mode, synthetic data only) there is no cap."""
    approval = gov.active_approval(s)
    if approval is None or approval.cohort_cap is None:  # attested approvals carry no cap (CR-02)
        return None
    studies, images = recs.usage(s)
    adding, used = (int(new_study), studies) if approval.cap_unit == "studies" else (new_images, images)
    return CAP_MESSAGE if adding and used + adding > approval.cohort_cap else None


def configure_approval(ctx: ServiceContext, actor: Actor, a: ApprovalInput, password: str | None) -> int:
    """The Custodian records an approval, confirming with their password; this ends pre-approval mode."""
    access.check(ctx, actor, "ethics.configure", "ethics.approval")
    access.confirm_password(ctx, actor, password, "ethics.configure", "ethics.approval")
    try:
        return record_approval(ctx, a, actor.user_id)
    except DeidError as exc:
        raise bad_request(str(exc), "ethics") from None


def is_preapproval(ctx: ServiceContext) -> bool:
    with ctx.db.session() as s:
        return gov.active_approval(s) is None


def assert_not_preapproval(s: Session) -> None:
    """Called by every release, re-identification sample and catalogue export (TR-COH-05)."""
    if gov.active_approval(s) is None:
        raise AppError(409, "preapproval", PREAPPROVAL_REFUSAL)


_VIEW_FIELDS = (
    "approval_ref", "approval_date", "attested",
    "committee_name", "protocol_version", "expiry_date", "archive_start",
    "waiver_cutoff", "cohort_cap", "cap_unit", "notice_start", "optout_window_days", "legal_opinion",
    "legal_opinion_date", "active", "created_at", "created_by",
)  # fmt: skip


def _approval_dict(a: EthicsApproval) -> dict[str, object]:
    out: dict[str, object] = {"approval_id": a.id}
    out |= {f: getattr(a, f) for f in _VIEW_FIELDS}
    out["ec_amendment_refs"] = json.loads(a.ec_amendment_refs_json or "[]")
    return out


def view(ctx: ServiceContext, actor: Actor) -> dict[str, object]:
    """The active approval, the history and the cohort usage, for the Custodian's ethics screen (Phase 6).
    Staff-entered configuration only; the committee name stays on this Custodian-only screen (D-051)."""
    access.check(ctx, actor, "ethics.configure", "ethics.view")
    with ctx.db.session() as s:
        rows = [_approval_dict(a) for a in gov.approvals(s)]
        studies, images = recs.usage(s)
    active = next((r for r in rows if r["active"]), None)
    return {
        "preapproval": active is None,
        "attestation": ATTESTATION,
        "active": active,
        "history": rows,
        "usage": {"studies": studies, "images": images},
    }
