"""Review mode (SPEC §6.3), a Custodian setting, audited ``review_mode.changed``. TR-QA-03 (partial).

Only ``every_record`` (the default: each record approved by a reviewer) is built. ``sample`` is refused until
open decision D9 (review mode at full volume) is made (owner decision D1, 25 Nov 2026; SPEC §16 X18).
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.auth.errors import Actor, AppError
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.store import audit
from app.store.repos import settings as cfg

KEY = "review_mode"
EVERY_RECORD = "every_record"
SAMPLE_DEFERRED = "Review mode 'sample' is deferred until decision D9; only every_record is available."


def review_mode(s: Session) -> str:
    return cfg.get(s, KEY) or EVERY_RECORD


def set_review_mode(ctx: ServiceContext, actor: Actor, mode: str) -> str:
    access.check(ctx, actor, "ethics.configure", "review_mode.set")
    if mode == "sample":
        raise AppError(422, "review_mode_deferred", SAMPLE_DEFERRED)
    if mode != EVERY_RECORD:
        raise AppError(422, "review_mode", "review_mode must be every_record.")
    with ctx.db.transaction() as s:
        before = review_mode(s)
        cfg.put(s, KEY, mode, actor.user_id, now_iso())
        audit.append_event(
            s, "review_mode.changed", "setting", KEY, {"from": before, "to": mode}, actor.user_id
        )
    return mode
