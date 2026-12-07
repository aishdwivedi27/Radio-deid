"""EC annual report (SPEC §14). TR-ECR-01.

On the synthetic cohort: releases by licensee, channel and modality; exclusions by reason; suppression;
withdrawals and the licensee holding a withdrawn record; consents; list versions; re-identification tests;
breaches; allowlist and rule versions; key events. IDs and counts only: no legal name, tester name, breach
description, committee name or patient identifier. The export is audited ``export.created`` (ec_report).
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import zipfile
from collections import defaultdict
from typing import Any

import pytest

from app.auth.errors import Actor, AppError
from app.services.context import now_iso
from app.services.governance import breaches
from app.services.records.withdraw import add_flags, apply_withdrawals
from app.services.release.create import create_release
from app.services.release.inputs import ReleaseRequest
from app.services.reports import ec_annual
from app.store import audit
from app.store.models.records import Exclusion
from tests.release.conftest import CUSTODIAN, REVIEWER, TODAY, Cohort

AUDITOR = Actor("u_auditor", frozenset({"auditor"}))
SECRET_TEXT = [
    "Synthetic Research Labs",
    "Synthetic Red Team",
    "Synthetic Test EC",
    "linkage attempt",
    "drill at the front desk",
    "Rao",
    "Kiran",
    "ACC-",
    "DEMO-RX",
    "SYNTHETIC-DEMO",
]


def _populate(c: Cohort) -> dict[str, Any]:
    out: dict[str, Any] = {}
    out["release"] = create_release(
        c.ctx, REVIEWER, ReleaseRequest("release", "LAB-01", filter={"modality": "CR"})
    )
    out["catalogue"] = create_release(c.ctx, REVIEWER, ReleaseRequest("catalogue", "MKT-01"))
    out["reid"] = create_release(
        c.ctx, REVIEWER, ReleaseRequest("reid_sample", "RED-01", sample_size=50, modality="CR")
    )
    withdrawn = c.patients["A"][0]
    add_flags(c.ctx, "OPT_OUT", [(c.code(withdrawn), None, None)], CUSTODIAN.user_id)
    apply_withdrawals(c.ctx)
    add_flags(
        c.ctx,
        "CONSENT",
        [
            (c.code(c.patients["C"][0]), "Yes", TODAY.isoformat()),
            (c.code(c.patients["C"][1]), "No", TODAY.isoformat()),
        ],
        CUSTODIAN.user_id,
    )
    with c.ctx.db.transaction() as s:
        s.add(
            Exclusion(
                job_id="J1",
                study_key="k" * 64,
                source_name_hash="h" * 64,
                patient_code="P" + "0" * 12,
                reason="DOSE_SCREEN",
                rule_id="E-DOSE",
                rules_version="1.0",
                evidence="{}",
                created_at=now_iso(),
            )
        )
        audit.append_event(
            s, "key.backup_requested", "key", "-", {"outcome": "not_available"}, CUSTODIAN.user_id
        )
    now = dt.datetime.now().astimezone().replace(microsecond=0)
    b = breaches.open_breach(
        c.ctx,
        CUSTODIAN,
        breaches.BreachInput(
            now - dt.timedelta(hours=5),
            "drill at the front desk",
            [out["release"]["release_id"]],
            ["LAB-01"],
            "notes",
        ),
    )
    breaches.ec_notified(c.ctx, CUSTODIAN, b["id"], now - dt.timedelta(hours=1))
    out["breach_id"] = b["id"]
    return out


def _report(c: Cohort, start: dt.date | None = None, end: dt.date | None = None) -> tuple[str, str, str]:
    s, e = ec_annual.default_range()
    name, data = ec_annual.build_zip(c.ctx, AUDITOR, start or s, end or e)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert sorted(z.namelist()) == ["ec_annual.csv", "ec_annual.md"]
        return name, z.read("ec_annual.csv").decode("utf-8"), z.read("ec_annual.md").decode("utf-8")


def _sections(text: str) -> dict[str, list[dict[str, str]]]:
    by: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in csv.DictReader(io.StringIO(text)):
        by[row["section"]].append(row)
    return by


def test_report_contents(cohort: Cohort) -> None:  # TR-ECR-01
    made = _populate(cohort)
    _, text, md = _report(cohort)
    sec = _sections(text)
    rel_id, cat_id = made["release"]["release_id"], made["catalogue"]["release_id"]
    releases = {(r["ref_id"], r["modality"]): r for r in sec["releases"]}
    assert releases[(rel_id, "CR")]["licensee_id"] == "LAB-01" and releases[(rel_id, "CR")]["records"] == "52"
    assert (
        releases[(rel_id, "CR")]["channel"] == "direct" and releases[(rel_id, "CR")]["category"] == "release"
    )
    assert {r["channel"] for r in sec["releases"]} == {"direct", "marketplace", "reid_test"}
    assert {r["licensee_id"] for r in sec["releases"]} == {"LAB-01", "MKT-01", "RED-01"}
    supp = {r["ref_id"]: r for r in sec["suppression"]}
    assert supp[rel_id]["count"] == "4"  # the CR HAND group below k
    assert int(supp[cat_id]["count"]) >= 1  # the catalogue shows "<5" for the small cell
    assert [(r["category"], r["ref_id"], r["count"]) for r in sec["exclusions"]] == [
        ("DOSE_SCREEN", "E-DOSE", "1")
    ]
    assert [(r["category"], r["count"]) for r in sec["withdrawals"]] == [("OPT_OUT", "1")]
    held = {r["licensee_id"]: r for r in sec["withdrawn_held_by_licensee"]}
    assert held["LAB-01"]["records"] == "1" and held["LAB-01"]["detail"] == "no_deletion_certificate"
    assert {(r["category"], r["count"]) for r in sec["consents"]} == {("Yes", "1"), ("No", "1")}
    assert {r["category"] for r in sec["list_versions"]} == {"OPT_OUT", "CONSENT"}
    assert {(r["modality"], r["category"], r["count"]) for r in sec["reid_tests"]} == {
        ("CR", "pass", "50"),
        ("MR", "pass", "50"),
    }
    [br] = sec["breaches"]
    assert br["ref_id"] == f"BR-{made['breach_id']}" and br["category"] == "open"
    assert br["count"] == "1" and br["records"] == "1"  # one release, one licensee affected
    assert "hours_to_ec=4.0" in br["detail"] and "within_72h=yes" in br["detail"]
    kinds = {r["category"] for r in sec["allowlist_rules"]}
    assert {"current", "in_use"} <= kinds
    assert any(r["records"] == "62" for r in sec["allowlist_rules"] if r["category"] == "in_use")
    assert [r["category"] for r in sec["key_events"]] == ["key.backup_requested"]
    head = {r["category"]: r["ref_id"] for r in sec["report"]}
    assert head["ethics_approval_ref"] == "EC-TEST-REL" and head["approval_date"] == "2026-01-01"
    assert head["protocol_version"] == ""  # CR-02: not stored for an attested approval
    assert "attested by the Custodian, letter held on file" in md
    for title in (
        "## Releases",
        "By licensee:",
        "By channel:",
        "By modality:",
        "## Breaches",
        "## Allowlist and rule changes",
        "## Key events",
    ):
        assert title in md, title
    assert "| LAB-01 | 1 | 52 |" in md


def test_ids_and_counts_only(cohort: Cohort) -> None:
    _populate(cohort)
    _, text, md = _report(cohort)
    blob = (text + md).lower()
    needles = SECRET_TEXT + [p for g in cohort.patients.values() for p in g]
    needles += [cohort.code(p) for g in cohort.patients.values() for p in g]  # not even patient codes
    assert [n for n in needles if n.lower() in blob] == []


def test_range_filters_and_audit(cohort: Cohort) -> None:
    _populate(cohort)
    old = dt.date(2020, 1, 1)
    name, text, _ = _report(cohort, old, dt.date(2020, 12, 31))
    assert name == "ec_annual_2020-01-01_2020-12-31.zip"
    sec = _sections(text)
    assert set(sec) <= {"report", "allowlist_rules"}  # nothing happened in 2020; current versions only
    with cohort.ctx.db.session() as s:
        ev = [
            e
            for e in audit.list_events(s, audit.AuditFilter(action="export.created"), 500, 0)
            if e.target_type == "ec_report"
        ]
    assert ev and json.loads(ev[0].details_json)["type"] == "ec_report"
    with pytest.raises(AppError) as exc:
        ec_annual.build_zip(cohort.ctx, AUDITOR, dt.date(2026, 2, 1), dt.date(2026, 1, 1))
    assert exc.value.status == 422
    with pytest.raises(AppError) as exc:
        ec_annual.build_zip(cohort.ctx, REVIEWER, old, old)
    assert exc.value.status == 403
