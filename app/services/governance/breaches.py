"""Breach log (SPEC §14). TR-BRCH-01, TR-BRCH-02.

A breach records discovered_at, a description (no identifying data), the affected releases and
licensees, EC notified at, statutory notes and closed_at. Until EC notification is recorded the list shows
the hours left of the 72-hour deadline (negative once overdue). The Custodian can pause **all** releases
while a breach is open; ``releases_paused`` is a gate pre-check for every export (Phase 5 increment 4).
Closing a breach lifts its pause. Audit events carry the breach ID and counts, never the description.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from typing import Any

from app.auth.errors import Actor, AppError, conflict, not_found
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.store import audit
from app.store.models.release import Breach
from app.store.repos import registers as reg

DEADLINE_HOURS = 72
MAX_TEXT = 2000
PAUSE_PERMISSION = "ethics.configure"  # Custodian only (TR-BRCH-02 "set by the Custodian")


@dataclass(frozen=True)
class BreachInput:
    discovered_at: dt.datetime
    description: str
    affected_release_ids: list[str] = field(default_factory=list)
    affected_licensee_ids: list[str] = field(default_factory=list)
    statutory_notes: str = ""


def _invalid(message: str) -> AppError:
    return AppError(422, "breach_invalid", message)


def _aware(value: dt.datetime) -> dt.datetime:
    return value if value.tzinfo else value.astimezone()


def _now() -> dt.datetime:
    return dt.datetime.fromisoformat(now_iso())


def hours_left(b: Breach, now: dt.datetime | None = None) -> float | None:
    """Hours until the 72-hour EC notification deadline; None once EC notification is recorded."""
    if b.ec_notified_at is not None:
        return None
    elapsed = ((now or _now()) - dt.datetime.fromisoformat(b.discovered_at)).total_seconds() / 3600
    return round(DEADLINE_HOURS - elapsed, 1)


def _view(b: Breach) -> dict[str, Any]:
    left = hours_left(b)
    keys = ("id", "discovered_at", "description", "ec_notified_at", "statutory_notes", "closed_at")
    out = {k: getattr(b, k) for k in keys}
    out.update(
        affected=json.loads(b.affected_json or "{}"),
        state="closed" if b.closed_at else "open",
        hours_left=left,
        overdue=left is not None and left < 0,
        releases_paused=b.releases_paused,
        opened_by=b.opened_by,
        paused_by=b.paused_by,
        paused_at=b.paused_at,
        closed_by=b.closed_by,
    )
    return out


def list_breaches(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    access.check(ctx, actor, "breaches.manage", "breaches.list")
    with ctx.db.session() as s:
        return {"items": [_view(b) for b in reg.breaches(s)], "releases_paused": reg.releases_paused(s)}


def releases_paused(ctx: ServiceContext) -> bool:
    with ctx.db.session() as s:
        return reg.releases_paused(s)


def open_breach(ctx: ServiceContext, actor: Actor, data: BreachInput) -> dict[str, Any]:
    access.check(ctx, actor, "breaches.manage", "breaches.open")
    discovered = _aware(data.discovered_at).replace(microsecond=0)
    if discovered > _now():
        raise _invalid("discovered_at is in the future.")
    if (
        not data.description.strip()
        or len(data.description) > MAX_TEXT
        or len(data.statutory_notes) > MAX_TEXT
    ):
        raise _invalid(f"description is required; texts are at most {MAX_TEXT} characters.")
    affected = {
        "release_ids": sorted(set(data.affected_release_ids)),
        "licensee_ids": sorted(set(data.affected_licensee_ids)),
    }
    with ctx.db.transaction() as s:
        if any(reg.get_release(s, r) is None for r in affected["release_ids"]):
            raise _invalid("an affected release does not exist.")
        if any(reg.get_licensee(s, li) is None for li in affected["licensee_ids"]):
            raise _invalid("an affected licensee does not exist.")
        row = reg.add_breach(
            s,
            {
                "discovered_at": discovered.isoformat(),
                "description": data.description.strip(),
                "affected_json": json.dumps(affected, sort_keys=True),
                "statutory_notes": data.statutory_notes,
                "opened_by": actor.user_id,
            },
        )
        details = {"releases": len(affected["release_ids"]), "licensees": len(affected["licensee_ids"])}
        audit.append_event(s, "breach.opened", "breach", str(row.id), details, actor.user_id)
        return _view(row)


def _open_row(s: Any, breach_id: int) -> Breach:
    row = reg.get_breach(s, breach_id)
    if row is None:
        raise not_found("No such breach.")
    if row.closed_at is not None:
        raise conflict("The breach is closed.", "breach_closed")
    return row


def ec_notified(
    ctx: ServiceContext, actor: Actor, breach_id: int, at: dt.datetime | None = None
) -> dict[str, Any]:
    access.check(ctx, actor, "breaches.manage", "breaches.ec_notified")
    when = _aware(at).replace(microsecond=0) if at else _now()
    if when > _now():
        raise _invalid("ec_notified_at is in the future.")
    with ctx.db.transaction() as s:
        row = _open_row(s, breach_id)
        if row.ec_notified_at is not None:
            raise conflict("EC notification is already recorded.", "already_notified")
        discovered = dt.datetime.fromisoformat(row.discovered_at)
        if when < discovered:
            raise _invalid("ec_notified_at is before discovered_at.")
        row.ec_notified_at = when.isoformat()
        hours = round((when - discovered).total_seconds() / 3600, 1)
        details = {"hours_after_discovery": hours, "within_deadline": hours <= DEADLINE_HOURS}
        audit.append_event(s, "breach.ec_notified", "breach", str(row.id), details, actor.user_id)
        return _view(row)


def close_breach(
    ctx: ServiceContext, actor: Actor, breach_id: int, statutory_notes: str | None = None
) -> dict[str, Any]:
    access.check(ctx, actor, "breaches.manage", "breaches.close")
    if statutory_notes is not None and len(statutory_notes) > MAX_TEXT:
        raise _invalid(f"statutory_notes is at most {MAX_TEXT} characters.")
    with ctx.db.transaction() as s:
        row = _open_row(s, breach_id)
        if statutory_notes is not None:
            row.statutory_notes = statutory_notes
        was_paused = row.releases_paused
        row.closed_at, row.closed_by, row.releases_paused = now_iso(), actor.user_id, False
        details = {"pause_lifted": was_paused, "ec_notified": row.ec_notified_at is not None}
        audit.append_event(s, "breach.closed", "breach", str(row.id), details, actor.user_id)
        return _view(row)


def set_pause(ctx: ServiceContext, actor: Actor, breach_id: int, paused: bool) -> dict[str, Any]:
    access.check(ctx, actor, PAUSE_PERMISSION, "breaches.pause")
    with ctx.db.transaction() as s:
        row = _open_row(s, breach_id)
        if row.releases_paused != paused:
            row.releases_paused = paused
            row.paused_by, row.paused_at = (actor.user_id, now_iso()) if paused else (None, None)
            action = "breach.paused" if paused else "breach.resumed"
            audit.append_event(s, action, "breach", str(row.id), {"releases_paused": paused}, actor.user_id)
        return _view(row)
