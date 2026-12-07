"""Ethics approvals for tests (CR-02, D-065).

``attested`` is the approval as the app records it now: the Custodian's attestation, the reference number
and the approval date. ``legacy_approval`` writes an approval as it was recorded before CR-02 (expiry,
legal opinion, opt-out notice and window, consent cut-off, archive start, cohort cap) straight into the
store, so the tests can show that such an approval keeps enforcing what it stored.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from app.services.context import ServiceContext, now_iso
from app.services.governance.ethics import ApprovalInput
from app.store.repos import governance as gov

ATTESTED_JSON: dict[str, Any] = {
    "attested": True,
    "approval_ref": "EC-DEMO-001",
    "approval_date": "2026-09-01",
}


def attested(ref: str = "EC-TEST-001", date: dt.date = dt.date(2026, 1, 1)) -> ApprovalInput:
    return ApprovalInput(approval_ref=ref, approval_date=date, attested=True)


LEGACY: dict[str, Any] = {
    "committee_name": "Synthetic Test EC",
    "approval_ref": "EC-TEST-001",
    "protocol_version": "1.0",
    "approval_date": "2026-01-01",
    "expiry_date": "2028-01-01",
    "archive_start": "2020-01-01",
    "waiver_cutoff": "2026-12-31",
    "cohort_cap": 1000,
    "cap_unit": "studies",
    "notice_start": "2026-01-01",
    "optout_window_days": 60,
    "legal_opinion": True,
    "legal_opinion_date": "2026-01-02",
}


def legacy_approval(ctx: ServiceContext, user_id: str = "u_custodian", **kw: Any) -> int:
    """A pre-CR-02 approval (dates as ISO strings or ``dt.date``; ``ec_amendment_refs`` as a sequence)."""
    fields = {**LEGACY, **kw}
    refs = list(fields.pop("ec_amendment_refs", ()))
    fields = {k: (v.isoformat() if isinstance(v, dt.date) else v) for k, v in fields.items()}
    fields |= {"attested": False, "ec_amendment_refs_json": json.dumps(refs), "created_by": user_id}
    with ctx.db.transaction() as s:
        return gov.add_approval(s, fields, now_iso()).id
