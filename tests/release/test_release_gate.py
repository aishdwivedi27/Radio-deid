"""The release gate G1-G11 and small-group suppression (SPEC §13.2, §13.3, §13.7). TR-GATE-01..11,
TR-SGS-01..03, TR-LIC-04, TR-BRCH-02, TR-REID-01, TR-REID-03; T11, T12, T13, T14, T15 (release part).

A failed gate writes nothing (no release row, no folder) and is audited ``gate.failed``; no role, flag or
setting skips a check. CR-02 (D-065): the cohort's approval is attested, so G2 and G3 are ``n/a``; the
expiry, legal-opinion, opt-out window and cap checks run on an approval recorded before CR-02.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest

from app.auth.errors import AppError
from app.services.governance import breaches, licensees, reid_tests
from app.services.release.create import create_release
from app.services.release.inputs import ReleaseRequest
from app.store.models.audit import AuditEvent
from app.store.models.release import Release
from tests.helpers.approvals import legacy_approval
from tests.release.conftest import CUSTODIAN, REF, REVIEWER, TODAY, Cohort, licensee, reid
from tests.services.conftest import make_ctx

NOT_APPLIED = {"G2", "G3"}  # CR-02: opt-out notice, window and list are kept by the centre


def _legacy(c: Cohort, **kw: Any) -> None:
    legacy_approval(c.ctx, CUSTODIAN.user_id, **{"approval_ref": REF, **kw})


def _gate_fail(c: Cohort, **kw: Any) -> dict[str, str]:
    with pytest.raises(AppError) as exc:
        create_release(
            c.ctx, REVIEWER, ReleaseRequest(**{"export_type": "release", "licensee_id": "LAB-01", **kw})
        )
    assert exc.value.status == 409 and exc.value.code == "gate_failed", exc.value.message
    return {g["check"]: g["result"] for g in exc.value.extra["gate"]}


def _nothing_written(c: Cohort) -> None:
    with c.ctx.db.session() as s:
        assert s.query(Release).count() == 0
        failed = [json.loads(e.details_json) for e in s.query(AuditEvent).filter_by(action="gate.failed")]
    assert failed, "gate.failed not audited"
    assert not c.ctx.paths.releases_dir.exists() or not any(c.ctx.paths.releases_dir.iterdir())


def _release(c: Cohort, **kw: Any) -> dict[str, Any]:
    return create_release(
        c.ctx, REVIEWER, ReleaseRequest(**{"export_type": "release", "licensee_id": "LAB-01", **kw})
    )


def test_t11_small_group_withheld(cohort: Cohort) -> None:  # T11, TR-SGS-01..03, TR-GATE-08
    out = _release(cohort)
    m = out["manifest"]
    assert m["small_group_suppressed_count"] == 4  # the 4-patient CR HAND group
    assert m["counts"]["records"] == 58 and m["counts"]["by_modality"] == {
        "CR": {"records": 52, "images": 52},
        "MR": {"records": 6, "images": 6},
    }
    expected = {f"G{i}": "n/a" if f"G{i}" in NOT_APPLIED else "pass" for i in range(1, 12)}
    assert {g["check"]: g["result"] for g in m["gate"]} == expected
    assert m["ec_approval_ref"] == REF and m["ec_approval_attested"] is True
    assert m["ec_approval_expiry"] is None and m["ec_name"] is None and m["optout_list_version"] == ""
    with cohort.ctx.db.session() as s:
        hand = {cohort.code(p) for p in cohort.patients["B"]}
        rows = [json.loads(e.details_json) for e in s.query(AuditEvent).filter_by(action="release.created")]
    assert rows[0]["small_group_suppressed"] == 4
    from app.services.records.query import list_records

    finalised = {r["record_id"]: r["patient_code"] for r in list_records(cohort.ctx)}
    released = {r["record_id"] for r in _records(cohort, out["release_id"])}
    assert not {rid for rid, pc in finalised.items() if pc in hand} & released  # withheld ...
    assert len(finalised) == 62  # ... but still finalised (they may qualify later)


def _records(c: Cohort, release_id: str) -> list[dict[str, Any]]:
    from app.services.release.query import get_release

    return list(get_release(c.ctx, REVIEWER, release_id)["records"])


def test_t12_optout_window_not_ended(cohort: Cohort) -> None:  # T12, TR-GATE-02 (pre-CR-02 approval)
    _legacy(cohort, notice_start=TODAY - dt.timedelta(days=10))
    gate = _gate_fail(cohort)
    assert gate["G2"] == "fail" and gate["G1"] == "pass" and gate["G3"] == "n/a"
    _nothing_written(cohort)


def test_attested_approval_passes_g1_without_letter_details(cohort: Cohort) -> None:  # CR-02
    m = _release(cohort)["manifest"]
    gate = {g["check"]: g for g in m["gate"]}
    assert gate["G1"]["result"] == "pass" and "attested" in gate["G1"]["reason"]
    for check in NOT_APPLIED:
        assert gate[check]["result"] == "n/a" and "outside the app" in gate[check]["reason"]
    assert gate["G9"]["result"] == "pass" and "no cap" in gate["G9"]["reason"]


def test_g1_expired_pre_cr02_approval(cohort: Cohort) -> None:
    _legacy(cohort, expiry_date=TODAY - dt.timedelta(days=1))
    assert _gate_fail(cohort)["G1"] == "fail"


def test_g1_preapproval_and_expired(tmp_path: Any) -> None:  # TR-GATE-01, TR-COH-05
    ctx = make_ctx(tmp_path)
    licensees.create_licensee(ctx, CUSTODIAN, "LAB-01", licensee())
    with pytest.raises(AppError) as exc:
        create_release(ctx, REVIEWER, ReleaseRequest("release", "LAB-01"))
    gate = {g["check"]: g for g in exc.value.extra["gate"]}
    assert gate["G1"]["result"] == "fail" and "pre-approval" in gate["G1"]["reason"]
    assert gate["G8"]["result"] == "fail"  # nothing to release
    ctx.db.dispose()


def test_g1_no_legal_opinion(cohort: Cohort) -> None:  # pre-CR-02 approval
    _legacy(cohort, legal_opinion=False)
    assert _gate_fail(cohort)["G1"] == "fail"


def test_g3_not_applied_without_optout_list(cohort: Cohort) -> None:  # TR-GATE-03 removed by CR-02
    from app.store.models.governance import ListVersion

    with cohort.ctx.db.session() as s:
        assert s.query(ListVersion).filter_by(list_type="OPT_OUT").count() == 0
    m = _release(cohort)["manifest"]
    assert {g["check"]: g["result"] for g in m["gate"]}["G3"] == "n/a"


def test_g4_licence_expired_and_no_dac(cohort: Cohort) -> None:  # TR-GATE-04, TR-LIC-05
    licensees.create_licensee(cohort.ctx, CUSTODIAN, "OLD-01",
                              licensee(licence_start=TODAY - dt.timedelta(days=400),
                                       licence_expiry=TODAY - dt.timedelta(days=1)))  # fmt: skip
    assert _gate_fail(cohort, licensee_id="OLD-01")["G4"] == "fail"
    licensees.create_licensee(
        cohort.ctx, CUSTODIAN, "NODAC-1", licensee(dac_approval_ref=None, dac_approval_date=None)
    )
    assert _gate_fail(cohort, licensee_id="NODAC-1")["G4"] == "fail"


def test_t13_first_release_needs_ec_notified(cohort: Cohort) -> None:  # T13, TR-GATE-05, TR-LIC-04
    licensees.create_licensee(cohort.ctx, CUSTODIAN, "NEW-01", licensee(ec_notified_date=None))
    gate = _gate_fail(cohort, licensee_id="NEW-01")
    assert gate["G5"] == "fail" and gate["G4"] == "pass"
    _nothing_written(cohort)
    licensees.update_licensee(cohort.ctx, CUSTODIAN, "NEW-01", licensee(ec_notified_date=TODAY))
    _release(cohort, licensee_id="NEW-01")
    view = licensees.get_licensee(cohort.ctx, REVIEWER, "NEW-01")
    assert view["first_release_at"] is not None  # recorded; G5 now passes as "not the first release"
    licensees.update_licensee(cohort.ctx, CUSTODIAN, "NEW-01", licensee(ec_notified_date=None))
    _release(cohort, licensee_id="NEW-01")


def test_t14_reid_fail_blocks_modality(cohort: Cohort) -> None:  # T14, TR-GATE-06, TR-REID-03
    reid_tests.record_test(cohort.ctx, CUSTODIAN, reid("MR", reidentified=1))
    assert _gate_fail(cohort)["G6"] == "fail"
    assert _release(cohort, filter={"modality": "CR"})["manifest"]["counts"]["by_modality"].keys() == {"CR"}
    reid_tests.record_test(cohort.ctx, CUSTODIAN, reid("MR"))  # remediated, passed again
    assert "MR" in _release(cohort)["manifest"]["counts"]["by_modality"]


def test_t15_marketplace_release_fails_g11(cohort: Cohort) -> None:  # T15 release part, TR-GATE-11
    gate = _gate_fail(cohort, licensee_id="MKT-01")
    assert gate["G11"] == "fail"
    _nothing_written(cohort)


def test_g9_outside_cohort_and_cap(cohort: Cohort) -> None:  # TR-GATE-09
    from app.services.governance.ethics import record_approval
    from tests.helpers.approvals import attested

    record_approval(cohort.ctx, attested(ref="EC-OTHER"), CUSTODIAN.user_id)
    assert _gate_fail(cohort)["G9"] == "fail"  # records carry EC-TEST-REL, not in the new approval
    _legacy(cohort, approval_ref="EC-OTHER", ec_amendment_refs=(REF,))
    assert _release(cohort)["state"] == "complete"
    _legacy(cohort, cohort_cap=10)  # a pre-CR-02 approval's cap still holds
    assert _gate_fail(cohort)["G9"] == "fail"


def test_g10_tampered_folder_fails(cohort: Cohort) -> None:  # TR-GATE-10
    from app.services.records.query import list_records

    chest = {cohort.code(p) for p in cohort.patients["A"]}
    rid = next(r["record_id"] for r in list_records(cohort.ctx) if r["patient_code"] in chest)
    rj = cohort.ctx.paths.records_dir / rid / "record.json"
    data = json.loads(rj.read_bytes())
    data["n_images"] += 1
    rj.write_text(json.dumps(data), encoding="utf-8")
    assert _gate_fail(cohort)["G10"] == "fail"  # one record of 58 is enough


def test_breach_pause_refuses_every_export(cohort: Cohort) -> None:  # TR-BRCH-02
    b = breaches.open_breach(
        cohort.ctx, CUSTODIAN, breaches.BreachInput(dt.datetime.now().astimezone(), "drill")
    )
    breaches.set_pause(cohort.ctx, CUSTODIAN, b["id"], True)
    for export_type in ("release", "catalogue"):
        with pytest.raises(AppError) as exc:
            create_release(cohort.ctx, REVIEWER, ReleaseRequest(export_type, "LAB-01"))
        assert exc.value.code == "releases_paused"
    breaches.close_breach(cohort.ctx, CUSTODIAN, b["id"])
    assert _release(cohort)["state"] == "complete"


def test_t10_next_release_excludes_withdrawn(cohort: Cohort) -> None:  # T10 regression, TR-WDR-03, G7
    from app.services.records.withdraw import add_flags

    first = _release(cohort)["manifest"]
    vip = [(cohort.code(cohort.patients["A"][0]), None, None)]
    add_flags(cohort.ctx, "STAFF_VIP", vip, CUSTODIAN.user_id)
    second = _release(cohort)["manifest"]
    assert second["counts"]["records"] == first["counts"]["records"] - 1
    assert second["withdrawn_excluded_count"] == 1
    add_flags(
        cohort.ctx, "MEDICO_LEGAL", [(cohort.code(cohort.patients["A"][1]), None, None)], CUSTODIAN.user_id
    )
    third = _release(cohort)["manifest"]
    assert (
        third["withdrawn_excluded_count"] == 2
        and third["counts"]["records"] == first["counts"]["records"] - 2
    )


def test_reid_sample_gates_and_size(cohort: Cohort) -> None:  # TR-REID-01
    out = create_release(
        cohort.ctx, REVIEWER, ReleaseRequest("reid_sample", "RED-01", sample_size=50, modality="CR")
    )
    m = out["manifest"]
    assert m["channel"] == "reid_test" and m["counts"]["records"] == 50
    results = {g["check"]: g["result"] for g in m["gate"]}
    assert {c for c, r in results.items() if r == "n/a"} == {"G2", "G3", "G4", "G5", "G6", "G11"}
    with pytest.raises(AppError) as exc:
        create_release(
            cohort.ctx, REVIEWER, ReleaseRequest("reid_sample", "LAB-01", sample_size=50, modality="CR")
        )
    assert exc.value.status == 422
    with pytest.raises(AppError) as exc:
        create_release(
            cohort.ctx, REVIEWER, ReleaseRequest("reid_sample", "RED-01", sample_size=50, modality="MR")
        )
    assert exc.value.code == "gate_failed" and "G8" in exc.value.message  # 6 MR records: too few
    for bad in (
        {"sample_size": 20, "modality": "CR"},
        {"sample_size": 50},
        {"sample_size": 101, "modality": "CR"},
    ):
        with pytest.raises(AppError) as exc:
            create_release(cohort.ctx, REVIEWER, ReleaseRequest("reid_sample", "RED-01", **bad))
        assert exc.value.status == 422


def test_request_validation(cohort: Cohort) -> None:
    for req in (
        ReleaseRequest("bulk", "LAB-01"),
        ReleaseRequest("release", "LAB-01", record_ids=("S000000000000",)),
        ReleaseRequest("release", "LAB-01", filter={"colour": "red"}),
        ReleaseRequest("release", "LAB-01", record_ids=("S0",), filter={"modality": "CR"}),
        ReleaseRequest("catalogue", "MKT-01", record_ids=("S000000000000",)),
    ):
        with pytest.raises(AppError) as exc:
            create_release(cohort.ctx, REVIEWER, req)
        assert exc.value.status == 422, req
    with pytest.raises(AppError) as exc:
        create_release(cohort.ctx, REVIEWER, ReleaseRequest("release", "NO-SUCH"))
    assert exc.value.status == 404
    with pytest.raises(AppError) as exc:
        create_release(cohort.ctx, CUSTODIAN, ReleaseRequest("release", "LAB-01"))
    assert exc.value.status == 403  # releases.create is Admin and Reviewer only


def test_custom_curation_filter(cohort: Cohort) -> None:  # TR-LIC-03, SPEC 13.6
    f = {
        "modality": "CR",
        "body_part": "chest",
        "sex": "F",
        "age_band": "40-44",
        "year_from": 2026,
        "year_to": 2026,
    }
    m = _release(cohort, filter=f)["manifest"]
    assert m["counts"]["records"] == 52 and m["cohort_filter"]["body_part"] == "chest"
    gate = _gate_fail(cohort, filter={"year_from": 2020, "year_to": 2021})
    assert gate["G8"] == "fail"  # nothing in that range: no empty package
    for bad in ({"year_from": 2027, "year_to": 2026}, {"year_from": "soon"}):
        with pytest.raises(AppError) as exc:
            _release(cohort, filter=bad)
        assert exc.value.status == 422
