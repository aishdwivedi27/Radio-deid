"""Gather what the release gate needs, after re-applying the patient flags (SPEC §13.1-§13.7).
TR-GATE-01..11, TR-SGS-01..03, TR-LIC-03, TR-REID-01, TR-WDR-03.

Order: withdrawals are applied first (G7 "flags re-applied now"); the pool is the latest finalised version
of each record (or the record_ids asked for), narrowed by the cohort filter; withdrawn, excluded and
flagged (OPT_OUT, STAFF_VIP, MEDICO_LEGAL) records are dropped and counted; small groups are withheld
(release, re-identification sample) and a re-identification sample is drawn. Every fact the gate checks is
then measured on the final set itself, so G7-G10 re-check what selection did.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.auth.errors import AppError, not_found
from app.deid.eligibility.rules import face_amendment_ref
from app.deid.release import gate, sample, suppression
from app.services.context import ServiceContext
from app.services.governance import reid_tests
from app.services.records import detail
from app.store.repos import governance as gov
from app.store.repos import records as recs
from app.store.repos import registers as reg

BLOCKING_FLAGS = frozenset({"OPT_OUT", "STAFF_VIP", "MEDICO_LEGAL"})
DROPPED_STATES = frozenset({"withdrawn", "excluded"})
OK = frozenset({"pass", "n/a"})
_rng = random.SystemRandom()


@dataclass(frozen=True)
class ReleaseRequest:
    export_type: str
    licensee_id: str
    record_ids: tuple[str, ...] = ()
    filter: dict[str, Any] | None = None
    sample_size: int | None = None
    modality: str | None = None


@dataclass
class Selection:
    rows: list[dict[str, Any]] = field(default_factory=list)  # the final set (finalised record rows)
    withdrawn_excluded: int = 0
    suppressed: int = 0
    cohort_filter: dict[str, Any] = field(default_factory=dict)


def _invalid(message: str, code: str = "release_invalid") -> AppError:
    return AppError(422, code, message)


def check_request(req: ReleaseRequest) -> dict[str, Any]:
    if req.export_type not in gate.EXPORT_TYPES:
        raise _invalid("export_type must be release, reid_sample or catalogue.")
    if req.record_ids and req.filter:
        raise _invalid("give record_ids or a filter, not both.")
    try:
        f = suppression.validate_filter(req.filter)
    except ValueError as exc:
        raise _invalid(str(exc)) from None
    if req.export_type == "reid_sample":
        size = req.sample_size or gate.REID_MIN
        if not req.modality or not gate.REID_MIN <= size <= gate.REID_MAX or req.record_ids:
            raise _invalid("a reid_sample needs one modality and sample_size 50-100 (no record_ids).")
        f["modality"] = req.modality.upper()
    elif req.sample_size is not None or req.modality is not None:
        raise _invalid("sample_size and modality are for reid_sample only; use filter.modality.")
    if req.export_type == "catalogue" and req.record_ids:
        raise _invalid("a catalogue is built from a filter, not record_ids.")
    return f


def _pool(s: Session, req: ReleaseRequest) -> list[tuple[Any, dict[str, Any]]]:
    finalised = {r.record_id: r for r in recs.finalised_records(s)}
    if req.record_ids:
        unknown = [rid for rid in set(req.record_ids) if rid not in finalised]
        if unknown:
            raise _invalid(f"{len(unknown)} record_id(s) are not finalised records.", "unknown_records")
        records = [finalised[rid] for rid in sorted(set(req.record_ids))]
    else:
        records = list(finalised.values())
    out = []
    for record in records:
        ver = recs.get_version(s, record.record_id, record.finalised_version or 0)
        assert ver is not None
        out.append((record, json.loads(ver.row_json)))
    return out


def select(ctx: ServiceContext, s: Session, req: ReleaseRequest, f: dict[str, Any], k: int) -> Selection:
    flags = gov.flags_by_patient(s)
    sel = Selection(cohort_filter=f)
    candidates = []
    for record, row in _pool(s, req):
        if not suppression.matches(row, f):
            continue
        if record.state in DROPPED_STATES or flags.get(row["patient_code"], frozenset()) & BLOCKING_FLAGS:
            sel.withdrawn_excluded += 1
            continue
        candidates.append(row)
    if req.export_type == "catalogue":
        sel.rows = candidates  # small cells are shown as <k instead (G8)
        return sel
    kept = suppression.suppress(candidates, k)
    sel.suppressed = len(kept.withheld)
    sel.rows = [dict(r) for r in kept.kept]
    if req.export_type == "reid_sample":
        drawn = sample.draw(sel.rows, k, req.sample_size or gate.REID_MIN, _rng)
        sel.rows = [dict(r) for r in drawn]
    return sel


def _date(value: str | None) -> dt.date | None:
    return dt.date.fromisoformat(value[:10]) if value else None


def _approval(s: Session) -> gate.ApprovalFacts:
    a = gov.active_approval(s)
    if a is None:
        return gate.ApprovalFacts()
    refs = frozenset({a.approval_ref, *json.loads(a.ec_amendment_refs_json or "[]")})
    if a.attested:  # CR-02: reference and date only
        return gate.ApprovalFacts(active=True, attested=True, cohort_refs=refs)
    return gate.ApprovalFacts(
        active=True,
        expiry=_date(a.expiry_date),
        legal_opinion=bool(a.legal_opinion),
        notice_start=_date(a.notice_start),
        optout_window_days=a.optout_window_days or 0,
        cohort_refs=refs,
        cap=a.cohort_cap,
        cap_unit=a.cap_unit or "studies",
    )


def licensee_facts(s: Session, licensee_id: str) -> gate.LicenseeFacts:
    lic = reg.get_licensee(s, licensee_id)
    if lic is None:
        raise not_found("No such licensee.")
    return gate.LicenseeFacts(
        id=lic.id,
        type=lic.type,
        channel=lic.channel,
        dac_ref=lic.dac_approval_ref,
        dac_date=_date(lic.dac_approval_date),
        licence_start=_date(lic.licence_start),
        licence_expiry=_date(lic.licence_expiry),
        ec_notified=_date(lic.ec_notified_date),
        first_release=reg.first_release_at(s, lic.id) is None,
    )


def _qa_ok(ctx: ServiceContext, row: dict[str, Any], c7: dict[str, str]) -> bool:
    qa = row.get("qa") or {}
    passed = all(v in OK for v in (qa.get("auto_checks") or {}).values())
    passed = passed and all(v in OK for v in (qa.get("consistency_checks") or {}).values())
    if not passed or qa.get("decision") != "approved":
        return False
    with ctx.db.session() as s:
        images = [json.loads(i.row_json) for i in recs.finalised_images(s, row["record_id"])]
    latest = detail.image_rows(images, row)
    return bool(detail.badge(ctx, row, latest, c7)["status"] == "green")  # C1-C8 re-run on the folder now


def gate_input(
    ctx: ServiceContext, s: Session, req: ReleaseRequest, sel: Selection, lic: gate.LicenseeFacts, k: int
) -> gate.GateInput:
    approval = _approval(s)
    flags = gov.flags_by_patient(s)
    states = {r.record_id: r.state for r in recs.finalised_records(s)}
    studies, images = recs.usage(s)
    rows = sel.rows
    return gate.GateInput(
        export_type=req.export_type,
        today=dt.date.today(),
        approval=approval,
        licensee=lic,
        k=k,
        modalities=frozenset(m for r in rows for m in r.get("modalities") or []),
        passed_reid=frozenset(reid_tests.passed_modalities(s)),
        n_final=len(rows),
        smallest_group=suppression.smallest_group(rows),
        flagged_in_set=sum(
            1
            for r in rows
            if states.get(r["record_id"]) in DROPPED_STATES
            or flags.get(r["patient_code"], frozenset()) & BLOCKING_FLAGS
        ),
        outside_cohort=sum(1 for r in rows if r.get("cohort_ref") not in approval.cohort_refs),
        face_unapproved=face_unapproved(rows, approval.cohort_refs),
        cohort_used=studies if approval.cap_unit == "studies" else images,  # checked only with a cap
        qa_failed=0,  # measured by qa_failed() outside this session (it opens its own)
    )


def face_unapproved(rows: list[dict[str, Any]], refs: frozenset[str]) -> int:
    """G9 (D-068): face-in-scan records while the face ec_amendment_ref is pending or not approved."""
    ref = face_amendment_ref()
    approved = ref != "pending" and ref in refs
    return 0 if approved else sum(1 for r in rows if (r.get("qa") or {}).get("face_in_scan"))


def qa_failed(ctx: ServiceContext, rows: list[dict[str, Any]]) -> int:
    """G10: QA and review recorded as passed, and C1-C8 re-run on each output folder now. The C7 index is
    read once for the whole set (per record it made the gate grow with the square of the record count)."""
    with ctx.db.session() as s:
        c7 = recs.c7_index(s)
    return sum(1 for r in rows if not _qa_ok(ctx, r, c7))
