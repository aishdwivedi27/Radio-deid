"""Create a release, re-identification sample or catalogue: the gate first, always (SPEC §13.3-§13.7).
TR-GATE-01..11, TR-REL-01..03, TR-CAT-01..02, TR-REID-01, TR-SGS-01..04, TR-LIC-03, TR-LIC-04, TR-BRCH-02.

No role, flag or setting skips a check. A paused breach refuses every export before the gate. A failed
gate is audited ``gate.failed`` and nothing is written (409 with the gate report). A passed gate is
audited ``gate.passed`` with the release row in ``packaging``; once the package is in
``output/releases/<release_id>/`` the row becomes ``complete`` with its ``release_records`` and
``release.created`` + ``export.created`` are audited. ``release_id`` is random (``R`` + 12 hex): it is not
a de-identification number (non-negotiable 4).
"""

from __future__ import annotations

import dataclasses
import json
import secrets
from typing import Any

from sqlalchemy.orm import Session

from app.auth.errors import Actor, AppError
from app.deid import version as pipeline
from app.deid.release import catalogue as cat
from app.deid.release import gate
from app.deid.release import manifest as mf
from app.deid.schemas import allowlist, load_exclusion_rules
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.services.governance import breaches, reid_tests, release_config
from app.services.records.withdraw import apply_withdrawals
from app.services.release import package
from app.services.release.inputs import (
    ReleaseRequest,
    Selection,
    check_request,
    gate_input,
    licensee_facts,
    qa_failed,
    select,
)
from app.store import audit
from app.store.output import package as store_package
from app.store.repos import governance as gov
from app.store.repos import releases as rel

PAUSED = "Releases are paused while a breach is open (Custodian setting)."
CHANNEL = {"reid_sample": "reid_test"}


def _channel(req: ReleaseRequest, lic: gate.LicenseeFacts) -> str:
    if req.export_type in CHANNEL:
        return CHANNEL[req.export_type]
    if req.export_type == "release" and lic.type == "annotator":
        return "internal_annotation"
    return lic.channel


def _refuse(ctx: ServiceContext, actor: Actor, req: ReleaseRequest, details: dict[str, Any]) -> None:
    with ctx.db.transaction() as s:
        details = {"export_type": req.export_type, "licensee_id": req.licensee_id, **details}
        audit.append_event(s, "gate.failed", "release", req.licensee_id, details, actor.user_id)


def _manifest(
    s: Session,
    release_id: str,
    req: ReleaseRequest,
    lic: gate.LicenseeFacts,
    sel: Selection,
    report: gate.GateReport,
    actor: Actor,
    rows: list[dict[str, Any]],
    suppressed: int,
) -> dict[str, Any]:
    a = gov.active_approval(s)
    assert a is not None  # G1 passed
    optout = rel.latest_list_import(s, "OPT_OUT")
    latest = reid_tests.latest_by_modality(s)
    mods = sorted({m for r in rows for m in r.get("modalities") or []})
    versions = {
        key: sorted({str(r.get(key)) for r in rows if r.get(key)})
        for key in ("pipeline_version", "rules_version", "key_fingerprint")
    }
    return {
        "release_id": release_id,
        "export_type": req.export_type,
        "licensee_id": lic.id,
        "channel": _channel(req, lic),
        "dac_approval_ref": lic.dac_ref,
        "protocol_version": a.protocol_version,
        "ec_name": a.committee_name,
        "ec_approval_ref": a.approval_ref,
        "ec_approval_date": a.approval_date,
        "ec_approval_attested": bool(a.attested),
        "ec_approval_expiry": a.expiry_date,
        "waiver_cutoff_date": a.waiver_cutoff,
        "consent_basis_counts": mf.consent_counts(rows),
        "pipeline_version": ",".join(versions["pipeline_version"]) or pipeline.PIPELINE_VERSION,
        "allowlist_version": allowlist().version,
        "rules_version": ",".join(versions["rules_version"]) or str(load_exclusion_rules()["rules_version"]),
        "key_fingerprint": ",".join(versions["key_fingerprint"]),
        "cohort_filter": sel.cohort_filter or None,
        "counts": mf.counts(rows),
        "exclusions_by_reason": rel.exclusions_by_reason(s),
        "small_group_suppressed_count": suppressed,
        "withdrawn_excluded_count": sel.withdrawn_excluded,
        "optout_list_version": str(optout.id) if optout else "",
        "reid_test_refs": [f"REID-{latest[m].id}" for m in mods if m in latest and latest[m].passed],
        "gate": report.as_list(),
        "created_by": actor.user_id,
        "created_at": now_iso(),
    }


def _review_sheet(s: Session, rows: list[dict[str, Any]]) -> list[list[Any]]:
    versions = rel.version_rows(s, [(r["record_id"], r["record_version"]) for r in rows])
    sheet = []
    for r in rows:
        v = versions[(r["record_id"], r["record_version"])]
        flags = ";".join(json.loads(v.review_flags_json or "[]"))
        checks = ";".join(k for k, ok in sorted(json.loads(v.checks_json or "{}").items()) if ok)
        sheet.append(
            [r["record_id"], r["record_version"], v.reviewer_id, v.decided_at, v.state, checks, flags]
        )
    return sheet


def create_release(ctx: ServiceContext, actor: Actor, req: ReleaseRequest) -> dict[str, Any]:
    access.check(ctx, actor, "releases.create", "releases.create")
    f = check_request(req)
    if breaches.releases_paused(ctx):
        _refuse(ctx, actor, req, {"pre_check": "breach_pause"})
        raise AppError(409, "releases_paused", PAUSED)
    apply_withdrawals(ctx)  # G7: flags re-applied now
    with ctx.db.session() as s:
        lic = licensee_facts(s, req.licensee_id)
        if req.export_type == "reid_sample" and lic.type != "reid_tester":
            raise AppError(422, "release_invalid", "A reid_sample goes to a licensee of type reid_tester.")
        k = release_config.k_min(s)
        sel = select(ctx, s, req, f, k)
        facts = gate_input(ctx, s, req, sel, lic, k)
    report = gate.evaluate(dataclasses.replace(facts, qa_failed=qa_failed(ctx, sel.rows)))
    counts = {
        "records": len(sel.rows),
        "small_group_suppressed": sel.suppressed,
        "withdrawn_excluded": sel.withdrawn_excluded,
    }
    if not report.passed:
        _refuse(ctx, actor, req, {"failed": report.failed(), **counts})
        raise AppError(
            409,
            "gate_failed",
            "The release gate failed: " + ", ".join(report.failed()),
            {"gate": report.as_list(), "counts": counts},
        )
    return _package(ctx, actor, req, lic, sel, report, k)


def _shown_rows(catalogue: cat.Catalogue, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The records counted in a cell that is shown (k or more patients); they make the manifest counts."""
    shown = {
        (c["modality"], c["body_part"], c["age_band"], c["sex"], c["finding_category"], c["year"])
        for c in catalogue.rows
        if not c["patients"].startswith("<")
    }
    return [r for r in rows if cat.cell_of(r) in shown]


def _build(
    ctx: ServiceContext,
    release_id: str,
    manifest: dict[str, Any],
    report: gate.GateReport,
    rows: list[dict[str, Any]],
    sheet: list[list[Any]],
    catalogue: cat.Catalogue | None,
) -> str:
    """Write the package; on an error the release is marked failed at once (a crash is left to reconcile)."""
    try:
        return package.build(ctx, release_id, manifest, report.as_list(), rows, sheet, catalogue)
    except Exception:
        with ctx.db.transaction() as s:
            failed = rel.get(s, release_id)
            if failed is not None:
                rel.fail(s, failed, "packaging error")
        store_package.discard(ctx.paths.release_tmp / release_id)
        raise


def _package(
    ctx: ServiceContext,
    actor: Actor,
    req: ReleaseRequest,
    lic: gate.LicenseeFacts,
    sel: Selection,
    report: gate.GateReport,
    k: int,
) -> dict[str, Any]:
    release_id = "R" + secrets.token_hex(6).upper()
    catalogue = cat.build(sel.rows, k) if req.export_type == "catalogue" else None
    rows = sel.rows
    with ctx.db.transaction() as s:
        if catalogue is not None:
            rows = _shown_rows(catalogue, sel.rows)
        suppressed = catalogue.suppressed_cells if catalogue is not None else sel.suppressed
        manifest = _manifest(s, release_id, req, lic, sel, report, actor, rows, suppressed)
        sheet = _review_sheet(s, rows) if catalogue is None else []
        rel.add_release(
            s,
            {
                "id": release_id,
                "licensee_id": lic.id,
                "export_type": req.export_type,
                "channel": manifest["channel"],
                "gate_report_json": json.dumps(report.as_list()),
                "filter_json": json.dumps(sel.cohort_filter, sort_keys=True),
                "created_by": actor.user_id,
                "created_at": manifest["created_at"],
            },
        )
        audit.append_event(
            s, "gate.passed", "release", release_id, {"export_type": req.export_type}, actor.user_id
        )
    digest = _build(ctx, release_id, manifest, report, rows, sheet, catalogue)
    n_images = sum(int(r.get("n_images") or 0) for r in rows)
    with ctx.db.transaction() as s:
        done = rel.get(s, release_id)
        assert done is not None
        done.manifest_json = json.dumps(manifest, sort_keys=True)
        listed = [] if catalogue is not None else [(r["record_id"], r["record_version"]) for r in rows]
        rel.complete(s, done, listed, digest, n_images, now_iso())
        details = {
            "export_type": req.export_type,
            "licensee_id": lic.id,
            "records": len(rows),
            "images": n_images,
            "small_group_suppressed": suppressed,
            "withdrawn_excluded": sel.withdrawn_excluded,
        }
        audit.append_event(s, "release.created", "release", release_id, details, actor.user_id)
        audit.append_event(
            s, "export.created", "release", release_id, {"type": req.export_type}, actor.user_id
        )
    return {"release_id": release_id, "state": "complete", "zip_sha256": digest, "manifest": manifest}
