"""Release configuration (SPEC §13.2, §13.3): k for small-group suppression and N, the OPT_OUT list
freshness in days for gate G3. TR-SGS-02, TR-GATE-03; T18.

k defaults to 5 and the configuration rejects values below 5 (T18). N defaults to 30 (TRS: OPEN, default
30). Custodian only (``ethics.configure``); admins and reviewers may read it. Audited
``release_config.changed`` with the old and new values (numbers only). Review mode has its own setting
(``review.mode``) and is shown here read-only.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.auth.errors import Actor, AppError
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.services.review.mode import review_mode
from app.store import audit
from app.store.repos import settings as cfg

K_KEY, N_KEY = "release.k_min", "release.optout_freshness_days"
K_DEFAULT, K_FLOOR, K_MAX = 5, 5, 1000
N_DEFAULT, N_MIN, N_MAX = 30, 1, 365
READERS = ("ethics.configure", "releases.create")


def k_min(s: Session) -> int:
    return int(cfg.get(s, K_KEY) or K_DEFAULT)


def optout_freshness_days(s: Session) -> int:
    return int(cfg.get(s, N_KEY) or N_DEFAULT)


def _view(s: Session) -> dict[str, Any]:
    return {
        "k_min": k_min(s),
        "optout_freshness_days": optout_freshness_days(s),
        "review_mode": review_mode(s),
    }


def get_config(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    access.check_any(ctx, actor, READERS, "release_config.get")
    with ctx.db.session() as s:
        return _view(s)


def set_config(
    ctx: ServiceContext, actor: Actor, k: int | None = None, freshness_days: int | None = None
) -> dict[str, Any]:
    access.check(ctx, actor, "ethics.configure", "release_config.set")
    if k is not None and not K_FLOOR <= k <= K_MAX:
        raise AppError(422, "k_min", f"k must be at least {K_FLOOR} (SPEC §13.2) and at most {K_MAX}.")
    if freshness_days is not None and not N_MIN <= freshness_days <= N_MAX:
        raise AppError(422, "optout_freshness_days", f"optout_freshness_days must be {N_MIN}-{N_MAX}.")
    with ctx.db.transaction() as s:
        before = _view(s)
        for key, value in ((K_KEY, k), (N_KEY, freshness_days)):
            if value is not None:
                cfg.put(s, key, str(value), actor.user_id, now_iso())
        after = _view(s)
        changed = {k_: {"from": before[k_], "to": after[k_]} for k_ in ("k_min", "optout_freshness_days")}
        changed = {k_: v for k_, v in changed.items() if v["from"] != v["to"]}
        if changed:
            audit.append_event(s, "release_config.changed", "setting", "release", changed, actor.user_id)
        return after
