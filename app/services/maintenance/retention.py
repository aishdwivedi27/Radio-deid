"""Retention purge (SPEC §4): rejected work copies and withdrawn folders past ``retention_days``.

Owner decision D2 (25 Nov 2026): one Admin setting ``retention_days`` (default 7, at least 1) for both
``app_data/work/rejected/<record_id>/v<n>/`` (age from the reviewer's decision) and
``app_data/withdrawn/<record_id>/`` (age from the withdrawal). The worker calls ``tick`` often; the purge
runs at most once a day. Each purge that deletes something is audited ``retention.purged`` with record IDs
and counts only. ``withdrawals.jsonl/.csv`` and ``records.jsonl`` are never touched.
"""

from __future__ import annotations

import datetime as dt
import shutil
from typing import Any

from sqlalchemy import select

from app.auth.errors import Actor, AppError
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.store import audit
from app.store.models.governance import Withdrawal
from app.store.models.release import Breach
from app.store.repos import records as recs
from app.store.repos import settings as cfg

KEY = "retention_days"
LAST_RUN = "retention.last_run"
DEFAULT_DAYS = 7
INTERVAL = dt.timedelta(hours=24)


def _parse(ts: str | None) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(ts) if ts else None
    except ValueError:
        return None


def retention_days(ctx: ServiceContext) -> int:
    with ctx.db.session() as s:
        value = cfg.get(s, KEY)
    return int(value) if value else DEFAULT_DAYS


def set_retention_days(ctx: ServiceContext, actor: Actor, days: int) -> int:
    access.check(ctx, actor, "settings.technical", "settings.retention")
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 3650:
        raise AppError(422, "retention_days", "retention_days must be a whole number from 1 to 3650.")
    with ctx.db.transaction() as s:
        before = cfg.put(s, KEY, str(days), actor.user_id, now_iso())
        details = {"key": KEY, "from": int(before) if before else DEFAULT_DAYS, "to": days}
        audit.append_event(s, "settings.changed", "setting", KEY, details, actor.user_id)
    return days


def _breach_open(s: Any, breach_id: int) -> bool:
    breach = s.get(Breach, breach_id)
    return breach is not None and breach.closed_at is None


def purge(ctx: ServiceContext, now: dt.datetime | None = None) -> dict[str, Any]:
    now = now or dt.datetime.now().astimezone()
    days = retention_days(ctx)
    cutoff = now - dt.timedelta(days=days)
    rejected: list[str] = []
    withdrawn: list[str] = []
    with ctx.db.session() as s:
        for ver in recs.in_state(s, "rejected"):
            when = _parse(ver.decided_at)
            folder = ctx.paths.rejected_root / ver.record_id / f"v{ver.version}"
            if when is not None and when < cutoff and folder.is_dir():
                shutil.rmtree(folder)
                rejected.append(f"{ver.record_id}/v{ver.version}")
        for w in s.scalars(select(Withdrawal)):
            if w.breach_id is not None and _breach_open(s, w.breach_id):
                continue  # DEFECT: evidence kept until its breach is closed (D-061)
            when = _parse(w.withdrawn_at)
            folder = ctx.paths.withdrawn_dir / w.record_id
            if when is not None and when < cutoff and folder.is_dir():
                shutil.rmtree(folder)
                withdrawn.append(w.record_id)
    for parent in {ctx.paths.rejected_root / r.split("/")[0] for r in rejected}:
        if parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
    out = {"retention_days": days, "rejected": rejected, "withdrawn": withdrawn}
    if rejected or withdrawn:
        with ctx.db.transaction() as s:
            audit.append_event(s, "retention.purged", "retention", "work", out)
    return out


def tick(ctx: ServiceContext, now: dt.datetime | None = None) -> bool:
    """Run ``purge`` if it has not run in the last 24 hours. Returns True if it ran."""
    now = now or dt.datetime.now().astimezone()
    with ctx.db.session() as s:
        last = _parse(cfg.get(s, LAST_RUN))
    if last is not None and now - last < INTERVAL:
        return False
    purge(ctx, now)
    with ctx.db.transaction() as s:
        cfg.put(s, LAST_RUN, now.isoformat(timespec="seconds"), "system", now_iso())
    return True
