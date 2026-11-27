"""Records, versions and images (SPEC §4, §5). TR-REL-NF-01.

A version is finalised when ``finalised_at`` is set; it stays finalised even if the record is later
withdrawn (its line in records.jsonl is never rewritten). Finalised image rows are never changed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.store.models.records import Exclusion, Image, Record, RecordVersion, ReviewView

FINALISED = "finalised"
PENDING = "pending"


def get_record(s: Session, record_id: str) -> Record | None:
    return s.get(Record, record_id)


def get_version(s: Session, record_id: str, version: int) -> RecordVersion | None:
    return s.scalars(
        select(RecordVersion).where(RecordVersion.record_id == record_id, RecordVersion.version == version)
    ).first()


def versions(s: Session, record_id: str) -> Sequence[RecordVersion]:
    q = select(RecordVersion).where(RecordVersion.record_id == record_id).order_by(RecordVersion.version)
    return s.scalars(q).all()


def images(s: Session, record_id: str, state: str | None = None) -> Sequence[Image]:
    q = select(Image).where(Image.record_id == record_id)
    if state:
        q = q.where(Image.state == state)
    return s.scalars(q.order_by(Image.version, Image.image_id)).all()


def save_pending(
    s: Session,
    rec: dict[str, Any],
    version_fields: dict[str, Any],
    image_rows: Iterable[tuple[str, int, str, str]],
    now: str,
) -> RecordVersion:
    """Insert or replace the pending (not finalised) version ``version_fields['version']`` of a record and
    its pending image rows ``(image_id, version, sha256, row_json)``. ``rec`` holds record_id, patient_code,
    study_key and state."""
    record = s.get(Record, rec["record_id"])
    if record is None:
        record = Record(**rec, latest_version=version_fields["version"], created_at=now, updated_at=now)
        s.add(record)
    record.state, record.updated_at = rec["state"], now
    record.latest_version = max(record.latest_version, version_fields["version"])
    s.flush()
    ver = get_version(s, rec["record_id"], version_fields["version"])
    if ver is not None and ver.finalised_at is not None:
        raise ValueError("a finalised version cannot be replaced")
    if ver is None:
        ver = RecordVersion(record_id=rec["record_id"], created_at=now, **version_fields)
        s.add(ver)
    else:
        for k, v in version_fields.items():
            setattr(ver, k, v)
        ver.hold_reason = ver.finding_category = ver.reviewer_id = ver.decided_at = None
    s.execute(delete(Image).where(Image.record_id == rec["record_id"], Image.state == PENDING))
    for image_id, version, sha, row_json in image_rows:
        s.add(
            Image(
                image_id=image_id,
                record_id=rec["record_id"],
                version=version,
                state=PENDING,
                row_json=row_json,
                sha256=sha,
            )
        )
    s.flush()
    return ver


def finalised_records(s: Session) -> Sequence[Record]:
    return s.scalars(
        select(Record).where(Record.finalised_version.is_not(None)).order_by(Record.record_id)
    ).all()


def finalised_versions(s: Session, record_id: str | None = None) -> Sequence[RecordVersion]:
    q = select(RecordVersion).where(RecordVersion.finalised_at.is_not(None))
    if record_id:
        q = q.where(RecordVersion.record_id == record_id)
    return s.scalars(q.order_by(RecordVersion.finalised_at, RecordVersion.id)).all()


def finalised_images(s: Session, record_id: str | None = None) -> Sequence[Image]:
    q = select(Image).where(Image.state == FINALISED)
    if record_id:
        q = q.where(Image.record_id == record_id)
    return s.scalars(q.order_by(Image.record_id, Image.version, Image.image_id)).all()


def c7_index(s: Session) -> dict[str, str]:
    """Finalised record_id and image_id → study_key of the study they belong to (C7)."""
    keys = dict(s.execute(select(Record.record_id, Record.study_key)).all())
    out = {
        rid: keys[rid]
        for rid in s.scalars(select(Record.record_id).where(Record.finalised_version.is_not(None)))
    }
    for image_id, rid in s.execute(select(Image.image_id, Image.record_id).where(Image.state == FINALISED)):
        out[image_id] = keys[rid]
    return out


def usage(s: Session) -> tuple[int, int]:
    """(finalised studies, finalised images) for the cohort cap (TR-COH-04)."""
    studies = s.scalar(select(func.count()).select_from(Record).where(Record.finalised_version.is_not(None)))
    imgs = s.scalar(select(func.count()).select_from(Image).where(Image.state == FINALISED))
    return int(studies or 0), int(imgs or 0)


def exclusion_exists(s: Session, job_id: str, study_key: str) -> bool:
    q = select(Exclusion.id).where(Exclusion.job_id == job_id, Exclusion.study_key == study_key)
    return s.scalars(q).first() is not None


def add_view(s: Session, record_id: str, version: int, image_id: str, user_id: str, now: str) -> None:
    """Remember that ``user_id`` opened ``image_id`` of this pending version at full size (once)."""
    q = select(ReviewView.id).where(
        ReviewView.record_id == record_id,
        ReviewView.version == version,
        ReviewView.image_id == image_id,
        ReviewView.user_id == user_id,
    )
    if s.scalars(q).first() is None:
        s.add(
            ReviewView(
                record_id=record_id, version=version, image_id=image_id, user_id=user_id, viewed_at=now
            )
        )


def viewed(s: Session, record_id: str, version: int, user_id: str) -> set[str]:
    q = select(ReviewView.image_id).where(
        ReviewView.record_id == record_id, ReviewView.version == version, ReviewView.user_id == user_id
    )
    return set(s.scalars(q))


def in_state(s: Session, state: str) -> Sequence[RecordVersion]:
    """Every version in ``state`` (the retention purge compares the decision times itself)."""
    q = select(RecordVersion).where(RecordVersion.state == state)
    return s.scalars(q.order_by(RecordVersion.record_id, RecordVersion.version)).all()


def state_counts(s: Session) -> dict[str, int]:
    """Record versions per state (dashboard counts, Phase 6)."""
    rows = s.execute(select(RecordVersion.state, func.count()).group_by(RecordVersion.state)).all()
    return {state: int(n) for state, n in rows}


def finalised_on(s: Session, day: str) -> int:
    """Record versions finalised on ``day`` (YYYY-MM-DD, the station's local date)."""
    q = select(func.count()).select_from(RecordVersion).where(RecordVersion.finalised_at.like(f"{day}%"))
    return int(s.scalar(q) or 0)
