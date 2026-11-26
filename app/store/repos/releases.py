"""Releases and the facts the release gate reads from the DB (SPEC §13.3-§13.7). TR-GATE-01..11, TR-REL-01.

A release row is written as ``packaging`` once the gate passes, then made ``complete`` (with its
``release_records``) after the package is in place, or ``failed`` (by reconcile after a crash).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.store.models.governance import ListVersion
from app.store.models.records import Exclusion, RecordVersion
from app.store.models.release import Release, ReleaseRecord


def add_release(s: Session, fields: dict[str, Any]) -> Release:
    row = Release(**fields, state="packaging")
    s.add(row)
    s.flush()
    return row


def get(s: Session, release_id: str) -> Release | None:
    return s.get(Release, release_id)


def complete(
    s: Session, row: Release, records: Iterable[tuple[str, int]], zip_sha256: str, images: int, now: str
) -> None:
    n = 0
    for rid, ver in records:
        s.add(ReleaseRecord(release_id=row.id, record_id=rid, record_version=ver))
        n += 1
    row.state, row.zip_sha256, row.record_count, row.image_count = "complete", zip_sha256, n, images
    row.completed_at = now
    s.flush()


def fail(s: Session, row: Release, reason: str) -> None:
    row.state, row.failure_json = "failed", json.dumps({"reason": reason})
    s.flush()


def releases(s: Session) -> Sequence[Release]:
    return s.scalars(select(Release).order_by(Release.created_at.desc(), Release.id)).all()


def in_state(s: Session, state: str) -> Sequence[Release]:
    return s.scalars(select(Release).where(Release.state == state)).all()


def release_records(s: Session, release_id: str) -> list[tuple[str, int]]:
    q = select(ReleaseRecord.record_id, ReleaseRecord.record_version).where(
        ReleaseRecord.release_id == release_id
    )
    return [(str(r), int(v)) for r, v in s.execute(q.order_by(ReleaseRecord.record_id)).all()]


def latest_list_import(s: Session, list_type: str) -> ListVersion | None:
    q = select(ListVersion).where(ListVersion.list_type == list_type)
    return s.scalars(q.order_by(ListVersion.imported_at.desc(), ListVersion.id.desc())).first()


def exclusions_by_reason(s: Session) -> dict[str, int]:
    q = select(Exclusion.reason, func.count()).group_by(Exclusion.reason)
    return {str(r): int(n) for r, n in s.execute(q).all()}


def version_rows(s: Session, keys: Iterable[tuple[str, int]]) -> dict[tuple[str, int], RecordVersion]:
    """The record versions for (record_id, version) pairs."""
    wanted = set(keys)
    ids = {rid for rid, _ in wanted}
    if not ids:
        return {}
    q = select(RecordVersion).where(RecordVersion.record_id.in_(ids))
    return {(v.record_id, v.version): v for v in s.scalars(q) if (v.record_id, v.version) in wanted}
