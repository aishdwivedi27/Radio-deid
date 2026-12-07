"""Head CT/MR without defacing and the centre's decision on face-near MR (rules 1.3, D-068). TR-ELIG-07,
TR-REV-02, TR-GATE-09; T8 (review and release part).

Head CT reaches review marked ``qa.face_in_scan``. MR of a face-near region (here PNS) carries review flag
CENTRE_DECISION: no reviewer can approve it until the Custodian accepts it (password typed again, note
required); the Custodian may exclude it instead. Gate G9 fails for a face-in-scan record while the face
``ec_amendment_ref`` is pending or missing from the approval.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest

from app.deid.release import gate
from app.services.release import inputs
from tests.api.conftest import BAD_GUESS
from tests.deid.helpers import write_study
from tests.review.conftest import Site, audit_actions, pending_ids, start_job


def _one(site: Site, name: str, **kw: object) -> str:
    folder = site.inbox / name
    kw = {"n": 1, "patient_id": f"DEMO-F-{name}", "accession": f"ACC-{name}", "name": "Rao^Kiran", **kw}
    write_study(folder / "s", **kw)
    start_job(site, folder)
    [rid] = pending_ids(site)
    return rid


def _decide(site: Site, rid: str, decision: str, role: str = "custodian", **kw: Any) -> Any:
    body = {"version": 1, "decision": decision, "note": "Centre accepts the scan.",
            "password": site.station.passwords["custodian1"], **kw}  # fmt: skip
    return site.clients[role].post(f"/api/pending/{rid}/centre-decision", json=body)


def _approve_body(site: Site, rid: str) -> dict[str, Any]:
    d = site.clients["reviewer"].get(f"/api/pending/{rid}").json()
    checks = {c["code"]: True for c in d["required_checks"]}
    return {"version": d["version"], "finding_category": "NORMAL", "checks": checks, "note": "Checked."}


def test_head_ct_reaches_review_with_face_mark(site: Site) -> None:  # rules 1.3, D-068
    rid = _one(site, "ct", modality="CT", BodyPartExamined="HEAD")
    d = site.clients["reviewer"].get(f"/api/pending/{rid}").json()
    assert d["state"] == "awaiting_review" and d["face_in_scan"] is True
    assert "CENTRE_DECISION" not in d["review_flags"]
    codes = [c["code"] for c in d["required_checks"]]
    assert "face_released_as_scanned" in codes and "no_face_visible" not in codes  # owner, D-068
    batch = {"record_ids": [rid], "finding_category": "NORMAL", "checks": {"no_sensitive_context": True}}
    out = site.clients["reviewer"].post("/api/pending/approve-batch", json=batch).json()
    assert out["results"][0]["code"] == "face_individual"
    body = _approve_body(site, rid)
    body["checks"]["face_released_as_scanned"] = False
    r = site.clients["reviewer"].post(f"/api/pending/{rid}/approve", json=body)
    assert r.status_code == 422 and "face_released_as_scanned" in r.json()["message"]
    r = site.clients["reviewer"].post(f"/api/pending/{rid}/approve", json=_approve_body(site, rid))
    assert r.status_code == 200, r.text
    row = json.loads((site.ctx.paths.output_root / "records.jsonl").read_bytes().splitlines()[-1])
    assert row["qa"]["face_in_scan"] is True and row["rules_version"] == "1.3"


def test_face_near_mr_needs_custodian_accept(site: Site) -> None:  # rules 1.3, D-068
    rid = _one(site, "mr", modality="MR", StudyDescription="MRI PNS")
    rev = site.clients["reviewer"]
    d = rev.get(f"/api/pending/{rid}").json()
    assert "CENTRE_DECISION" in d["review_flags"] and d["centre_decision"]["decision"] is None
    r = rev.post(f"/api/pending/{rid}/approve", json=_approve_body(site, rid))
    assert r.status_code == 409 and r.json()["error"] == "centre_decision_required"
    for role in ("reviewer", "operator", "admin"):
        assert _decide(site, rid, "accept", role=role).status_code == 403
    assert _decide(site, rid, "accept", note="").json()["error"] == "note_required"
    assert _decide(site, rid, "accept", password=BAD_GUESS).json()["error"] == "reauth_invalid"
    assert _decide(site, rid, "maybe").json()["error"] == "decision"
    assert _decide(site, rid, "accept", version=2).json()["error"] == "stale_version"
    r = _decide(site, rid, "accept")
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert _decide(site, rid, "accept").json()["error"] == "centre_decided"
    assert rev.get(f"/api/pending/{rid}").json()["centre_decision"]["decision"] == "accepted"
    assert "record.centre_accepted" in audit_actions(site)
    r = rev.post(f"/api/pending/{rid}/approve", json=_approve_body(site, rid))
    assert r.status_code == 200, r.text


def test_face_near_mr_excluded_by_custodian(site: Site) -> None:  # rules 1.3, D-068
    rid = _one(site, "mrx", modality="MR", BodyPartExamined="NECK")
    r = _decide(site, rid, "exclude", note="Centre will not release neck MR.")
    assert r.status_code == 200 and r.json()["reason_code"] == "CENTRE_DECISION"
    assert not (site.ctx.paths.pending_root / rid).exists()
    assert site.clients["reviewer"].get(f"/api/pending/{rid}").status_code == 404
    assert not (site.ctx.paths.output_root / "records.jsonl").exists()
    assert "record.excluded" in audit_actions(site)


def test_decision_refused_without_flag(site: Site) -> None:
    rid = _one(site, "chest", modality="CT", BodyPartExamined="CHEST")
    assert _decide(site, rid, "accept").json()["error"] == "no_centre_decision"


def _gate_input(face_unapproved: int) -> gate.GateInput:
    approval = gate.ApprovalFacts(active=True, attested=True, cohort_refs=frozenset({"EC-1"}))
    lic = gate.LicenseeFacts(id="L", type="licensee", channel="direct")
    return gate.GateInput("release", dt.date(2026, 12, 7), approval, lic, face_unapproved=face_unapproved)


def test_g9_fails_for_face_records_without_amendment(monkeypatch: pytest.MonkeyPatch) -> None:  # TR-GATE-09
    g9 = {r.check: r for r in gate.evaluate(_gate_input(2)).results}["G9"]
    assert g9.result == "fail" and "not defaced" in g9.reason
    assert {r.check: r for r in gate.evaluate(_gate_input(0)).results}["G9"].result == "pass"
    rows = [{"qa": {"face_in_scan": True}}, {"qa": {}}, {}]
    assert inputs.face_unapproved(rows, frozenset({"EC-1", "pending"})) == 1  # pending is never approved
    monkeypatch.setattr(inputs, "face_amendment_ref", lambda: "EC-FACE-1")
    assert inputs.face_unapproved(rows, frozenset({"EC-1"})) == 1
    assert inputs.face_unapproved(rows, frozenset({"EC-1", "EC-FACE-1"})) == 0
