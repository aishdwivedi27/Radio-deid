"""Licensee register, re-identification tests and the breach log (SPEC §13.7, §14). TR-LIC-01..05,
TR-REID-02..03, TR-BRCH-01..02. Plain reads and writes; rules live in the governance services."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.store.models.release import Breach, Licensee, ReidTest, Release

# ---- licensees -------------------------------------------------------------------------------------------


def licensees(s: Session) -> Sequence[Licensee]:
    return s.scalars(select(Licensee).order_by(Licensee.id)).all()


def get_licensee(s: Session, licensee_id: str) -> Licensee | None:
    return s.get(Licensee, licensee_id)


def add_licensee(s: Session, fields: dict[str, Any], now: str) -> Licensee:
    row = Licensee(**fields, created_at=now)
    s.add(row)
    s.flush()
    return row


def update_licensee(s: Session, row: Licensee, fields: dict[str, Any], now: str) -> list[str]:
    """Apply ``fields``; returns the names of the fields that changed."""
    changed = [k for k, v in fields.items() if getattr(row, k) != v]
    for k in changed:
        setattr(row, k, fields[k])
    if changed:
        row.updated_at = now
        s.flush()
    return changed


def first_release_at(s: Session, licensee_id: str) -> str | None:
    """When the first complete release (not a catalogue) went to this licensee (TR-LIC-04)."""
    q = select(func.min(Release.created_at)).where(
        Release.licensee_id == licensee_id, Release.state == "complete", Release.export_type == "release"
    )
    value = s.scalar(q)
    return str(value) if value else None


# ---- re-identification tests -----------------------------------------------------------------------------


def reid_tests(s: Session, modality: str | None = None) -> Sequence[ReidTest]:
    q = select(ReidTest)
    if modality:
        q = q.where(ReidTest.modality == modality)
    return s.scalars(q.order_by(ReidTest.tested_on, ReidTest.id)).all()


def add_reid_test(s: Session, fields: dict[str, Any]) -> ReidTest:
    row = ReidTest(**fields)
    s.add(row)
    s.flush()
    return row


def get_release(s: Session, release_id: str) -> Release | None:
    return s.get(Release, release_id)


# ---- breaches --------------------------------------------------------------------------------------------


def breaches(s: Session, open_only: bool = False) -> Sequence[Breach]:
    q = select(Breach)
    if open_only:
        q = q.where(Breach.closed_at.is_(None))
    return s.scalars(q.order_by(Breach.discovered_at, Breach.id)).all()


def get_breach(s: Session, breach_id: int) -> Breach | None:
    return s.get(Breach, breach_id)


def add_breach(s: Session, fields: dict[str, Any]) -> Breach:
    row = Breach(**fields)
    s.add(row)
    s.flush()
    return row


def releases_paused(s: Session) -> bool:
    """True while any open breach has releases paused (TR-BRCH-02)."""
    q = select(func.count()).select_from(Breach).where(Breach.closed_at.is_(None), Breach.releases_paused)
    return bool(s.scalar(q))
