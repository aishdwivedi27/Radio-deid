"""Review actions over the API (SPEC §2, §4, §5.3, §6.3; criteria 2, 3; T4, T24 review part, T31 review
part). TR-REV-01..06, TR-ROLE-04, TR-QA-02, TR-QA-03.

Operators cannot approve; a reviewer cannot approve a record from their own job while separation of duties
is on; approval needs the record's checkboxes, a note when a review flag is present and (A7-I) every image
opened at full size; approval finalises and appends; reject and exclude append nothing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.governance.ethics import CAP_MESSAGE
from app.services.jobs import run
from app.store.models.records import RecordVersion
from tests.deid.helpers import write_study
from tests.deid.test_phi_leak_core import PLANTED, _leaks
from tests.helpers.approvals import legacy_approval
from tests.helpers.outputs import assert_outputs_consistent
from tests.jobs.conftest import folder_files, upload
from tests.review.conftest import Site, approve, audit_actions, pending_ids, ready_body, start_job


def _one(site: Site, name: str = "a", role: str = "operator", **kw: object) -> str:
    folder = site.inbox / name
    kw = {"n": 1, "patient_id": f"DEMO-R-{name}", "accession": f"ACC-{name}", "name": "Rao^Kiran", **kw}
    write_study(folder / "s", **kw)  # a named patient: the default "Demo^Patient" trips A2 on "Patient code"
    start_job(site, folder, role)
    [rid] = [r for r in pending_ids(site) if r not in site.extra.setdefault("seen", set())]
    site.extra["seen"].add(rid)
    return rid


def _lines(site: Site, name: str) -> list[bytes]:
    p = site.ctx.paths.output_root / name
    return p.read_bytes().splitlines() if p.exists() else []


def test_operator_cannot_approve(site: Site) -> None:  # criterion 3
    rid = _one(site)
    body = ready_body(site.clients["reviewer"], rid)
    r = site.clients["operator"].post(f"/api/pending/{rid}/approve", json=body)
    assert r.status_code == 403 and r.json()["error"] == "forbidden"
    assert not _lines(site, "records.jsonl")


def test_separation_of_duties_and_toggle(site: Site) -> None:  # criterion 3, TR-ROLE-04
    admin = site.clients["admin"]
    rid = _one(site, role="admin")  # the admin started this job
    r = admin.post(f"/api/pending/{rid}/approve", json=ready_body(admin, rid))
    assert r.status_code == 403 and r.json()["error"] == "separation_of_duties"
    assert (
        site.clients["reviewer"]
        .put("/api/settings/separation-of-duties", json={"enabled": False})
        .status_code
        == 403
    )
    assert admin.put("/api/settings/separation-of-duties", json={"enabled": False}).status_code == 200
    r = admin.post(f"/api/pending/{rid}/approve", json=ready_body(admin, rid))
    assert r.status_code == 200 and r.json()["status"] == "finalised"
    assert "sod.toggled" in audit_actions(site)


def _ocr_on(monkeypatch: pytest.MonkeyPatch, ner: bool = False) -> None:
    """Ultrasound needs OCR: with OCR off its images are excluded (OCR_UNCLEARED, D-013)."""
    monkeypatch.setattr(run, "OCR_ENABLED", True)
    monkeypatch.setattr(run, "NER_ENABLED", ner)


def test_approve_all_sample_records_outputs_consistent(
    site: Site, sample_inbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # criterion 2
    _ocr_on(monkeypatch, ner=True)
    assert upload(site.clients["operator"], folder_files(sample_inbox)).status_code == 202
    site.run()
    rev = site.clients["reviewer"]
    ids = pending_ids(site)
    assert len(ids) == 4
    bodies = []
    for rid in ids:
        r = approve(rev, rid)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["appended"]["record"]["json"]["record_id"] == rid
        assert out["appended"]["record"]["json"]["qa"]["decision"] == "approved"
        bodies.append(r.text)
    summary = assert_outputs_consistent(site.ctx.paths.output_root, site.ctx)
    assert len(_lines(site, "records.jsonl")) == 4 and pending_ids(site) == []
    assert summary is not None
    actions = audit_actions(site)
    assert actions.count("record.approved") == 4 and actions.count("record.finalised") == 4
    assert _leaks("\n".join(bodies), PLANTED) == []  # PHI: approval responses carry no identifier


def test_t4_pregnancy_check_blocks_until_ticked(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:  # T4
    _ocr_on(monkeypatch)
    rid = _one(site, "us", modality="US", PatientAge="030Y", BodyPartExamined="ABDOMEN")
    rev = site.clients["reviewer"]
    d = rev.get(f"/api/pending/{rid}").json()
    assert "PREGNANCY_CHECK" in d["review_flags"]
    codes = [c["code"] for c in d["required_checks"]]
    assert "no_pregnancy_visible" in codes and d["note_required"]
    body = {"version": d["version"], "finding_category": "NORMAL", "checks": {"no_sensitive_context": True}}
    r = rev.post(f"/api/pending/{rid}/approve", json=body)
    assert r.status_code == 422 and r.json()["error"] == "checks_required"
    assert "no_pregnancy_visible" in r.json()["message"]
    body["checks"]["no_pregnancy_visible"] = True
    assert rev.post(f"/api/pending/{rid}/approve", json=body).status_code == 422  # note still missing
    body["note"] = "No pregnancy visible on any image."
    assert rev.post(f"/api/pending/{rid}/approve", json=body).status_code == 200


def test_age_check_blocks_until_adult_confirmed(site: Site) -> None:  # rules 1.1 (D-067), TR-REV-02
    rid = _one(site, "noage", PatientAge=None, BodyPartExamined="CHEST")
    rev = site.clients["reviewer"]
    d = rev.get(f"/api/pending/{rid}").json()
    assert d["review_flags"] == ["AGE_CHECK"] and d["note_required"]
    assert [c["code"] for c in d["required_checks"]][0] == "patient_is_adult"
    body = {"version": d["version"], "finding_category": "NORMAL",
            "checks": {"no_sensitive_context": True}, "note": "Adult on the images."}  # fmt: skip
    r = rev.post(f"/api/pending/{rid}/approve", json=body)
    assert r.status_code == 422 and "patient_is_adult" in r.json()["message"]
    body["checks"]["patient_is_adult"] = True
    assert rev.post(f"/api/pending/{rid}/approve", json=body).status_code == 200


def test_t24_a7i_needs_pixel_check_note_and_full_view(site: Site) -> None:  # T24 review part
    rid = _one(site, "a7")
    with site.ctx.db.transaction() as s:  # flag raised by the OCR stage (tests/deid/test_ocr_mask.py T24)
        ver = s.query(RecordVersion).filter_by(record_id=rid).one()
        ver.review_flags_json = json.dumps(["A7-I"])
    rev = site.clients["reviewer"]
    d = rev.get(f"/api/pending/{rid}").json()
    assert d["full_view_required"] and d["note_required"]
    body = {"version": 1, "finding_category": "NORMAL", "checks": {"no_sensitive_context": True}}
    assert rev.post(f"/api/pending/{rid}/approve", json=body).json()["error"] == "checks_required"
    body["checks"]["pixels_checked"] = True
    assert rev.post(f"/api/pending/{rid}/approve", json=body).json()["error"] == "checks_required"
    body["note"] = "Masked corner text checked at full size."
    r = rev.post(f"/api/pending/{rid}/approve", json=body)
    assert r.status_code == 422 and r.json()["error"] == "full_view_required"
    assert rev.get(d["images"][0]["url"]).status_code == 200  # the 2048 px view does not count
    assert rev.post(f"/api/pending/{rid}/approve", json=body).json()["error"] == "full_view_required"
    assert rev.get(d["images"][0]["full_url"]).status_code == 200
    assert rev.post(f"/api/pending/{rid}/approve", json=body).status_code == 200
    events = site.clients["auditor"].get("/api/audit", params={"action": "record.approved"}).json()
    assert any("Masked corner text" in json.dumps(e) for e in events)  # TR-REV-05: note in the event


def test_t31_image_only_record_banner_and_approval(site: Site) -> None:  # T31 review part
    rid = _one(site, "img")
    rev = site.clients["reviewer"]
    d = rev.get(f"/api/pending/{rid}").json()
    assert d["no_report"] is True and d["finding_category_prefill"] is None
    assert d["banner_text"] == "No report — report-based exclusion rules were not applied."
    r = rev.post(f"/api/pending/{rid}/approve", json=ready_body(rev, rid, category="OTHER_ABNORMAL"))
    assert r.status_code == 200
    assert r.json()["appended"]["record"]["json"]["report"]["present"] is False


def test_finding_category_is_optional(site: Site) -> None:  # owner D-069, TR-REV-02
    """De-identification comes first: a record is approved untagged; a given code must still be known."""
    rid = _one(site, "untagged")
    rev = site.clients["reviewer"]
    body = ready_body(rev, rid)
    body["finding_category"] = "NOT_A_CODE"
    r = rev.post(f"/api/pending/{rid}/approve", json=body)
    assert r.status_code == 422 and r.json()["error"] == "finding_category"
    del body["finding_category"]
    r = rev.post(f"/api/pending/{rid}/approve", json=body)
    assert r.status_code == 200
    assert r.json()["appended"]["record"]["json"]["finding_category"] == ""
    assert json.loads(_lines(site, "records.jsonl")[-1])["finding_category"] == ""


def test_prefill_from_report(site: Site) -> None:
    folder = site.inbox / "rep"
    write_study(folder / "s", n=1, patient_id="DEMO-R-rep", accession="ACC-REP", name="Iyer^Mala")
    (folder / "s" / "ACC-REP_report.txt").write_text(
        "Undisplaced fracture of the radius.\n", encoding="utf-8"
    )
    start_job(site, folder)
    [rid] = pending_ids(site)
    d = site.clients["reviewer"].get(f"/api/pending/{rid}").json()
    assert d["no_report"] is False and d["finding_category_prefill"] == "FRACTURE"


def test_reject_appends_nothing_and_moves_to_rejected(site: Site) -> None:
    rid = _one(site)
    rev = site.clients["reviewer"]
    assert (
        rev.post(f"/api/pending/{rid}/reject", json={"version": 1, "reason_code": "blurry"}).status_code
        == 422
    )
    assert (
        rev.post(f"/api/pending/{rid}/reject", json={"version": 1, "reason_code": "other"}).status_code == 422
    )
    r = rev.post(
        f"/api/pending/{rid}/reject", json={"version": 1, "reason_code": "image_quality", "note": "blur"}
    )
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert not _lines(site, "records.jsonl") and not _lines(site, "images.jsonl")
    assert (site.ctx.paths.rejected_root / rid / "v1" / f"{rid}_preview.png").is_file()
    assert not (site.ctx.paths.pending_root / rid).exists() and pending_ids(site) == []
    assert "record.rejected" in audit_actions(site)
    assert (
        rev.post(f"/api/pending/{rid}/approve", json={"version": 1, "finding_category": "NORMAL"}).status_code
        == 404
    )


def test_exclude_deletes_work_copy(site: Site) -> None:
    rid = _one(site)
    rev = site.clients["reviewer"]
    r = rev.post(f"/api/pending/{rid}/exclude", json={"version": 1, "reason_code": "FACE_VISIBLE"})
    assert r.status_code == 200 and r.json()["status"] == "excluded"
    assert not (site.ctx.paths.pending_root / rid).exists() and not _lines(site, "records.jsonl")
    assert "record.excluded" in audit_actions(site)


def test_stale_version_and_auto_qa_failed_refused(site: Site) -> None:
    rid = _one(site)
    rev = site.clients["reviewer"]
    body = ready_body(rev, rid)
    r = rev.post(f"/api/pending/{rid}/approve", json={**body, "version": 2})
    assert r.status_code == 409 and r.json()["error"] == "stale_version"
    with site.ctx.db.transaction() as s:
        s.query(RecordVersion).filter_by(record_id=rid).one().state = "auto_qa_failed"
    r = rev.post(f"/api/pending/{rid}/approve", json=body)
    assert r.status_code == 409 and r.json()["error"] == "auto_qa_failed"


def test_cohort_cap_holds_the_record(site: Site) -> None:  # SPEC §5.3 step 2; a pre-CR-02 approval's cap
    rid = _one(site)
    legacy_approval(site.ctx, cohort_cap=0)
    rev = site.clients["reviewer"]
    r = rev.post(f"/api/pending/{rid}/approve", json=ready_body(rev, rid))
    assert r.status_code == 409 and r.json()["error"] == "held" and r.json()["message"] == CAP_MESSAGE
    d = rev.get(f"/api/pending/{rid}").json()
    assert d["state"] == "awaiting_review" and d["hold_reason"] == CAP_MESSAGE
    assert not _lines(site, "records.jsonl")


def test_batch_runs_each_record_on_its_own(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    _ocr_on(monkeypatch)
    folder = site.inbox / "batch"
    write_study(folder / "n", n=1, patient_id="DEMO-R-b1", accession="ACC-B1", name="Rao^Kiran")
    (folder / "n" / "ACC-B1_report.txt").write_text("Normal study.\n", encoding="utf-8")
    write_study(
        folder / "i", n=1, patient_id="DEMO-R-b2", accession="ACC-B2", name="Iyer^Mala"
    )  # image-only: no suggestion, approved untagged (finding category optional, D-069)
    write_study(folder / "u", n=1, patient_id="DEMO-R-b3", accession="ACC-B3", modality="US", name="Das^Rita",
                PatientAge="030Y", BodyPartExamined="ABDOMEN")  # fmt: skip
    start_job(site, folder)
    ids = pending_ids(site)
    assert len(ids) == 3
    rev = site.clients["reviewer"]
    r = rev.post(
        "/api/pending/approve-batch", json={"record_ids": ids, "checks": {"no_sensitive_context": True}}
    )
    assert r.status_code == 200
    out = r.json()
    by_code = {x.get("code", x["status"]) for x in out["results"]}
    assert out["finalised"] == 2 and out["failed"] == 1
    assert by_code == {"finalised", "flagged_individual"}
    rows = [json.loads(x) for x in _lines(site, "records.jsonl")]
    assert sorted(r["finding_category"] for r in rows) == ["", "NORMAL"]
    assert (
        site.clients["operator"].post("/api/pending/approve-batch", json={"record_ids": ids}).status_code
        == 403
    )


def test_review_mode_sample_is_deferred(site: Site) -> None:  # TR-QA-03 (partial, D1)
    cust = site.clients["custodian"]
    r = cust.put("/api/settings/review-mode", json={"review_mode": "sample"})
    assert r.status_code == 422 and r.json()["error"] == "review_mode_deferred"
    assert cust.put("/api/settings/review-mode", json={"review_mode": "every_record"}).status_code == 200
    assert (
        site.clients["admin"]
        .put("/api/settings/review-mode", json={"review_mode": "every_record"})
        .status_code
        == 403
    )
    assert "review_mode.changed" in audit_actions(site)
