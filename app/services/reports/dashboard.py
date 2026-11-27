"""Dashboard counts (Phase 6 UI, SPEC §14 expiry reminders and 72-hour breach countdown).

IDs and counts only. Every signed-in role sees the record counts; the running job and recent jobs need
``jobs.run``; open breaches need ``breaches.manage``; licence expiries need a licensee-register read
permission (D-046). No free text (breach descriptions, legal names) is returned here.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.auth.errors import Actor
from app.auth.permissions import has_permission
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.services.governance import breaches, licensees
from app.services.jobs import query as jobs_query
from app.store.repos import records as recs
from app.store.repos import registers as reg

RUNNING = ("uploading", "queued", "indexing", "processing", "cancelling")
RECENT_JOBS = 5
EXPIRY_WARNING_DAYS = 30


def _record_counts(ctx: ServiceContext) -> dict[str, int]:
    today = now_iso()[:10]
    with ctx.db.session() as s:
        states = recs.state_counts(s)
        finalised_today = recs.finalised_on(s, today)
    return {
        "awaiting_review": states.get("awaiting_review", 0),
        "auto_qa_failed": states.get("auto_qa_failed", 0),
        "rejected": states.get("rejected", 0),
        "finalised_today": finalised_today,
    }


def _jobs(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    rows = jobs_query.list_jobs(ctx, actor)
    running = [j for j in rows if j["status"] in RUNNING]
    keep = ("job_id", "source_kind", "status", "created_at", "finished_at", "done", "total")
    return {
        "running_job": {k: running[0][k] for k in keep} if running else None,
        "recent_jobs": [{k: j[k] for k in keep} for j in rows[:RECENT_JOBS]],
    }


def _breaches(ctx: ServiceContext) -> dict[str, Any]:
    with ctx.db.session() as s:
        items = [
            {
                "breach_id": b.id,
                "ec_notified": b.ec_notified_at is not None,
                "hours_left": breaches.hours_left(b),
            }
            for b in reg.breaches(s, open_only=True)
        ]
        paused = reg.releases_paused(s)
    return {"open_breaches": items, "releases_paused": paused}


def _expiries(ctx: ServiceContext) -> list[dict[str, Any]]:
    today = dt.date.fromisoformat(now_iso()[:10])
    limit = today + dt.timedelta(days=EXPIRY_WARNING_DAYS)
    out = []
    with ctx.db.session() as s:
        for lic in reg.licensees(s):
            if not lic.licence_expiry:
                continue
            expiry = dt.date.fromisoformat(lic.licence_expiry)
            if expiry <= limit:
                out.append(
                    {"licensee_id": lic.id, "licence_expiry": lic.licence_expiry, "expired": expiry < today}
                )
    return sorted(out, key=lambda r: str(r["licence_expiry"]))


def view(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    access.check(ctx, actor, "records.view", "dashboard.view")
    out: dict[str, Any] = {"counts": _record_counts(ctx), "running_job": None, "recent_jobs": None}
    if has_permission(actor.roles, "jobs.run"):
        out |= _jobs(ctx, actor)
    out["breaches"] = _breaches(ctx) if has_permission(actor.roles, "breaches.manage") else None
    readers = licensees.READERS
    out["licence_expiries"] = _expiries(ctx) if any(has_permission(actor.roles, p) for p in readers) else None
    return out
