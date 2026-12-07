"""Release configuration (SPEC §13.2): k for small-group suppression. TR-SGS-02; T18.

k defaults to 5 and the configuration rejects values below 5 (T18). Custodian only (``ethics.configure``);
admins and reviewers may read it. Audited ``release_config.changed`` with the old and new values (numbers
only). Review mode has its own setting (``review.mode``) and is shown here read-only.

CR-02 (D-065): N, the OPT_OUT list freshness for gate G3, is gone with the OPT_OUT import; a stored value
is ignored.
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

K_KEY = "release.k_min"
K_DEFAULT, K_FLOOR, K_MAX = 5, 5, 1000
READERS = ("ethics.configure", "releases.create")


def k_min(s: Session) -> int:
    return int(cfg.get(s, K_KEY) or K_DEFAULT)


def _view(s: Session) -> dict[str, Any]:
    return {"k_min": k_min(s), "review_mode": review_mode(s)}


def get_config(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    access.check_any(ctx, actor, READERS, "release_config.get")
    with ctx.db.session() as s:
        return _view(s)


def set_config(ctx: ServiceContext, actor: Actor, k: int | None = None) -> dict[str, Any]:
    access.check(ctx, actor, "ethics.configure", "release_config.set")
    if k is not None and not K_FLOOR <= k <= K_MAX:
        raise AppError(422, "k_min", f"k must be at least {K_FLOOR} (SPEC §13.2) and at most {K_MAX}.")
    with ctx.db.transaction() as s:
        before = k_min(s)
        if k is not None:
            cfg.put(s, K_KEY, str(k), actor.user_id, now_iso())
        after = _view(s)
        if after["k_min"] != before:
            changed = {"k_min": {"from": before, "to": after["k_min"]}}
            audit.append_event(s, "release_config.changed", "setting", "release", changed, actor.user_id)
        return after
