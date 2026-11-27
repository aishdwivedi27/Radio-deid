"""Reads for the EC annual report (SPEC §14). TR-ECR-01.

Each function takes a half-open range ``[lo, hi)`` of ISO date strings (``YYYY-MM-DD``). Stored
timestamps are local ISO strings, so a string comparison selects by local date. Only IDs, codes, dates
and counts are returned: no legal names, tester names, descriptions or notes.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.store.models.audit import AuditEvent
from app.store.models.governance import ListVersion, PatientFlag, Withdrawal
from app.store.models.records import Exclusion, RecordVersion
from app.store.models.release import Breach, Licensee, ReidTest, Release, ReleaseRecord


def releases(s: Session, lo: str, hi: str) -> list[dict[str, Any]]:
    """Complete releases created in the range, with the counts and suppression from their manifest."""
    q = select(Release).where(Release.state == "complete", Release.created_at >= lo, Release.created_at < hi)
    out = []
    for r in s.scalars(q.order_by(Release.created_at, Release.id)):
        m = json.loads(r.manifest_json or "{}")
        out.append(
            {
                "release_id": r.id,
                "licensee_id": r.licensee_id,
                "channel": r.channel,
                "export_type": r.export_type,
                "created_at": r.created_at,
                "records": r.record_count,
                "images": r.image_count,
                "by_modality": (m.get("counts") or {}).get("by_modality") or {},
                "suppressed": int(m.get("small_group_suppressed_count") or 0),
                "withdrawn_excluded": int(m.get("withdrawn_excluded_count") or 0),
            }
        )
    return out


def exclusions(s: Session, lo: str, hi: str) -> list[tuple[str, str, int]]:
    """(reason, rule_id, count) for exclusions recorded in the range."""
    q = (
        select(Exclusion.reason, Exclusion.rule_id, func.count())
        .where(Exclusion.created_at >= lo, Exclusion.created_at < hi)
        .group_by(Exclusion.reason, Exclusion.rule_id)
        .order_by(Exclusion.reason, Exclusion.rule_id)
    )
    return [(str(a), str(b), int(n)) for a, b, n in s.execute(q).all()]


def withdrawals(s: Session, lo: str, hi: str) -> list[tuple[str, int]]:
    q = (
        select(Withdrawal.reason, func.count())
        .where(Withdrawal.withdrawn_at >= lo, Withdrawal.withdrawn_at < hi)
        .group_by(Withdrawal.reason)
        .order_by(Withdrawal.reason)
    )
    return [(str(a), int(n)) for a, n in s.execute(q).all()]


def licensees_holding_withdrawn(s: Session, lo: str, hi: str) -> list[dict[str, Any]]:
    """Licensees that were sent (in a complete release, at any time) a record withdrawn in the range."""
    q = (
        select(Release.licensee_id, ReleaseRecord.release_id, ReleaseRecord.record_id)
        .join(Release, Release.id == ReleaseRecord.release_id)
        .join(Withdrawal, Withdrawal.record_id == ReleaseRecord.record_id)
        .where(Release.state == "complete", Withdrawal.withdrawn_at >= lo, Withdrawal.withdrawn_at < hi)
    )
    held: dict[str, tuple[set[str], set[str]]] = {}
    for lic, rel_id, rid in s.execute(q).all():
        rels, recs = held.setdefault(str(lic), (set(), set()))
        rels.add(str(rel_id))
        recs.add(str(rid))
    out = []
    for lic, (rels, recs) in sorted(held.items()):
        row = s.get(Licensee, lic)
        out.append(
            {
                "licensee_id": lic,
                "releases": len(rels),
                "records": len(recs),
                "deletion_certificate_date": (row.deletion_certificate_date if row else None) or "",
            }
        )
    return out


def consents(s: Session, lo: str, hi: str) -> dict[str, int]:
    """CONSENT list entries added in the range, by value (Yes / No)."""
    q = select(PatientFlag.consent_value).where(
        PatientFlag.flag_type == "CONSENT", PatientFlag.added_at >= lo, PatientFlag.added_at < hi
    )
    c = Counter(str(v or "unknown") for v in s.scalars(q))
    return dict(sorted(c.items()))


def list_versions(s: Session, lo: str, hi: str) -> Sequence[ListVersion]:
    q = select(ListVersion).where(ListVersion.imported_at >= lo, ListVersion.imported_at < hi)
    return s.scalars(q.order_by(ListVersion.imported_at, ListVersion.id)).all()


def reid_tests(s: Session, lo: str, hi: str) -> Sequence[ReidTest]:
    q = select(ReidTest).where(ReidTest.tested_on >= lo, ReidTest.tested_on < hi)
    return s.scalars(q.order_by(ReidTest.tested_on, ReidTest.id)).all()


def breaches(s: Session, lo: str, hi: str) -> Sequence[Breach]:
    """Breaches discovered or closed in the range, and any still open at its end."""
    q = select(Breach).where(
        ((Breach.discovered_at >= lo) & (Breach.discovered_at < hi))
        | ((Breach.closed_at >= lo) & (Breach.closed_at < hi))
        | ((Breach.discovered_at < hi) & (Breach.closed_at.is_(None)))
    )
    return s.scalars(q.order_by(Breach.discovered_at, Breach.id)).all()


def versions_in_use(s: Session, lo: str, hi: str) -> list[dict[str, Any]]:
    """Pipeline and rules versions of the record versions finalised in the range (first and last date)."""
    q = select(RecordVersion.row_json, RecordVersion.finalised_at).where(
        RecordVersion.finalised_at.is_not(None),
        RecordVersion.finalised_at >= lo,
        RecordVersion.finalised_at < hi,
    )
    seen: dict[tuple[str, str], list[Any]] = {}
    for row_json, at in s.execute(q).all():
        row = json.loads(row_json or "{}")
        key = (str(row.get("pipeline_version") or ""), str(row.get("rules_version") or ""))
        entry = seen.setdefault(key, [str(at), str(at), 0])
        entry[0], entry[1], entry[2] = min(entry[0], str(at)), max(entry[1], str(at)), entry[2] + 1
    return [
        {"pipeline_version": p, "rules_version": r, "first": v[0][:10], "last": v[1][:10], "records": v[2]}
        for (p, r), v in sorted(seen.items())
    ]


def events(s: Session, actions: Sequence[str], lo: str, hi: str) -> Sequence[AuditEvent]:
    q = select(AuditEvent).where(AuditEvent.action.in_(actions), AuditEvent.ts >= lo, AuditEvent.ts < hi)
    return s.scalars(q.order_by(AuditEvent.id)).all()
