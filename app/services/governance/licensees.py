"""Licensee register (SPEC §14). TR-LIC-01, TR-LIC-02, TR-LIC-04, TR-LIC-05.

Only the Custodian writes the register (``licensees.manage``), so DAC approval references and EC notified
dates are entered by the Custodian alone (TR-LIC-02). Admins and reviewers read it to prepare releases.
Each licensee shows its licence status for the dashboard: ``expired`` blocks releases (gate G4,
TR-LIC-05), ``expiring`` (within 30 days) is a reminder. The first release per licensee is read from the
releases table (TR-LIC-04; gate G5). Audit events carry the licensee ID and field names, never values.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.auth.errors import Actor, AppError, conflict, not_found
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.store import audit
from app.store.models.release import Licensee
from app.store.repos import registers as reg

LICENSEE_ID = re.compile(r"^[A-Z0-9-]{2,40}$")
TYPES = ("licensee", "annotator", "reid_tester")
CHANNELS = ("marketplace", "direct", "custom")
REMIND_DAYS = 30
READERS = ("licensees.manage", "releases.create")
DATE_FIELDS = (
    "dac_approval_date",
    "ec_notified_date",
    "licence_start",
    "licence_expiry",
    "confidentiality_date",
    "deletion_certificate_date",
)


@dataclass(frozen=True)
class LicenseeInput:
    legal_name: str
    type: str
    channel: str
    purpose: str = ""
    dac_approval_ref: str | None = None
    dac_approval_date: dt.date | None = None
    ec_notified_date: dt.date | None = None
    licence_ref: str | None = None
    licence_start: dt.date | None = None
    licence_expiry: dt.date | None = None
    confidentiality_date: dt.date | None = None  # annotators: confidentiality undertaking
    deletion_certificate_date: dt.date | None = None


def _invalid(message: str) -> AppError:
    return AppError(422, "licensee_invalid", message)


def _validate(i: LicenseeInput) -> dict[str, Any]:
    if not i.legal_name.strip() or len(i.legal_name) > 200:
        raise _invalid("legal_name is required (at most 200 characters).")
    if i.type not in TYPES:
        raise _invalid(f"type must be one of {', '.join(TYPES)}.")
    if i.channel not in CHANNELS:
        raise _invalid(f"channel must be one of {', '.join(CHANNELS)}.")
    if bool(i.dac_approval_ref) != bool(i.dac_approval_date):
        raise _invalid("dac_approval_ref and dac_approval_date go together.")
    if i.licence_start and i.licence_expiry and i.licence_start > i.licence_expiry:
        raise _invalid("licence_start is after licence_expiry.")
    for ref in (i.dac_approval_ref, i.licence_ref):
        if ref is not None and len(ref) > 80:
            raise _invalid("references are at most 80 characters.")
    fields = asdict(i)
    fields["legal_name"] = i.legal_name.strip()
    for k in DATE_FIELDS:
        fields[k] = fields[k].isoformat() if fields[k] else None
    for k in ("dac_approval_ref", "licence_ref"):
        fields[k] = fields[k] or None
    return fields


def licence_status(row: Licensee, today: dt.date) -> tuple[str, int | None]:
    """(status, days to expiry): ``no_licence``, ``expired``, ``expiring`` (≤ 30 days) or ``active``."""
    if not row.licence_expiry:
        return "no_licence", None
    days = (dt.date.fromisoformat(row.licence_expiry) - today).days
    if days < 0:
        return "expired", days
    return ("expiring" if days <= REMIND_DAYS else "active"), days


def view(s: Session, row: Licensee, today: dt.date) -> dict[str, Any]:
    status, days = licence_status(row, today)
    out = {k: getattr(row, k) for k in ("id", *LicenseeInput.__dataclass_fields__)}
    out.update(
        created_at=row.created_at,
        updated_at=row.updated_at,
        licence_status=status,
        days_to_expiry=days,
        first_release_at=reg.first_release_at(s, row.id),
    )
    return out


def list_licensees(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    access.check_any(ctx, actor, READERS, "licensees.list")
    today = dt.date.today()
    with ctx.db.session() as s:
        items = [view(s, r, today) for r in reg.licensees(s)]
    reminders = [
        {"id": i["id"], "licence_status": i["licence_status"], "days_to_expiry": i["days_to_expiry"]}
        for i in items
        if i["licence_status"] in ("expired", "expiring")
    ]
    return {"items": items, "reminders": reminders}


def get_licensee(ctx: ServiceContext, actor: Actor, licensee_id: str) -> dict[str, Any]:
    access.check_any(ctx, actor, READERS, "licensees.get")
    with ctx.db.session() as s:
        row = reg.get_licensee(s, licensee_id)
        if row is None:
            raise not_found("No such licensee.")
        return view(s, row, dt.date.today())


def create_licensee(
    ctx: ServiceContext, actor: Actor, licensee_id: str, data: LicenseeInput
) -> dict[str, Any]:
    access.check(ctx, actor, "licensees.manage", "licensees.create")
    if not LICENSEE_ID.match(licensee_id or ""):
        raise _invalid("id must be 2-40 characters: A-Z, 0-9 and '-'.")
    fields = _validate(data)
    with ctx.db.transaction() as s:
        if reg.get_licensee(s, licensee_id) is not None:
            raise conflict("A licensee with this id exists.", "licensee_exists")
        row = reg.add_licensee(s, {"id": licensee_id, **fields}, now_iso())
        set_fields = sorted(k for k, v in fields.items() if v not in (None, ""))
        details = {"op": "created", "fields": set_fields}
        audit.append_event(s, "licensee.changed", "licensee", licensee_id, details, actor.user_id)
        return view(s, row, dt.date.today())


def update_licensee(
    ctx: ServiceContext, actor: Actor, licensee_id: str, data: LicenseeInput
) -> dict[str, Any]:
    access.check(ctx, actor, "licensees.manage", "licensees.update")
    fields = _validate(data)
    with ctx.db.transaction() as s:
        row = reg.get_licensee(s, licensee_id)
        if row is None:
            raise not_found("No such licensee.")
        changed = reg.update_licensee(s, row, fields, now_iso())
        if changed:
            details = {"op": "updated", "fields": sorted(changed)}
            audit.append_event(s, "licensee.changed", "licensee", licensee_id, details, actor.user_id)
        return view(s, row, dt.date.today())
