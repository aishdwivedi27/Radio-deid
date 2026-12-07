"""Phase 6 increment 1: the read endpoints the UI screens need, and the OCR/NER switches.

GET /api/dashboard (sections by role, IDs and counts only), GET /api/ethics/approval, GET /api/lists,
GET /api/settings (output root, OCR/NER, date-mode lock) and PUT /api/settings/processing (audited).
Synthetic data only.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.deid.keys import load_or_create_key
from app.services.jobs import processing
from app.store import audit
from tests.api.conftest import GOOD, Station
from tests.api.test_governance_audit import APPROVAL
from tests.deid.helpers import write_study
from tests.services.conftest import FAST, ingest_folder

Staffed = tuple[Station, dict[str, TestClient]]


def test_dashboard_sections_follow_the_role(staffed: Staffed, tmp_path: Path) -> None:
    station, clients = staffed
    write_study(tmp_path / "in" / "s1", 1)
    [res] = ingest_folder(
        station.ctx, tmp_path / "in" / "s1", load_or_create_key(station.ctx.paths.key_path), FAST
    )
    assert res.status == "awaiting_review"
    seen = {}
    for role, c in clients.items():
        r = c.get("/api/dashboard")
        assert r.status_code == 200, (role, r.text)
        seen[role] = r.json()
        assert seen[role]["counts"] == {"awaiting_review": 1, "auto_qa_failed": 0, "rejected": 0,
                                        "finalised_today": 0}  # fmt: skip
    assert seen["operator"]["recent_jobs"] == [] and seen["operator"]["running_job"] is None
    assert seen["admin"]["recent_jobs"] == []
    for role in ("custodian", "reviewer", "auditor"):
        assert seen[role]["recent_jobs"] is None
    assert seen["custodian"]["breaches"] == {"open_breaches": [], "releases_paused": False}
    assert seen["admin"]["breaches"] is not None
    for role in ("operator", "reviewer", "auditor"):
        assert seen[role]["breaches"] is None
    for role in ("custodian", "admin", "reviewer"):
        assert seen[role]["licence_expiries"] == []
    for role in ("operator", "auditor"):
        assert seen[role]["licence_expiries"] is None


def test_dashboard_lists_open_breach_and_expiring_licence_without_free_text(staffed: Staffed) -> None:
    _, clients = staffed
    cust = clients["custodian"]
    r = cust.post("/api/breaches", json={"discovered_at": "2026-01-01T09:00:00+05:30",
                                         "description": "Lost USB stick (demo text)"})  # fmt: skip
    assert r.status_code == 201, r.text
    lic = {"id": "LAB-01", "legal_name": "Demo Lab Pvt Ltd", "type": "licensee", "channel": "direct",
           "licence_expiry": "2020-01-01"}  # fmt: skip
    assert cust.post("/api/licensees", json=lic).status_code == 201
    body = cust.get("/api/dashboard").json()
    [b] = body["breaches"]["open_breaches"]
    assert b["ec_notified"] is False and b["hours_left"] < 0
    assert body["licence_expiries"] == [
        {"licensee_id": "LAB-01", "licence_expiry": "2020-01-01", "expired": True}
    ]
    text = cust.get("/api/dashboard").text
    assert "Lost USB" not in text and "Demo Lab" not in text


def test_ethics_view_is_custodian_only_and_shows_history(staffed: Staffed) -> None:
    _, clients = staffed
    cust = clients["custodian"]
    before = cust.get("/api/ethics/approval").json()
    assert before["preapproval"] is True and before["active"] is None and before["history"] == []
    assert cust.post("/api/ethics/approval", json={**APPROVAL, "password": GOOD}).status_code == 200
    after = cust.get("/api/ethics/approval").json()
    assert after["preapproval"] is False and after["active"]["approval_ref"] == "EC-DEMO-001"
    assert after["active"]["ec_amendment_refs"] == [] and len(after["history"]) == 1
    active = after["active"]
    assert active["attested"] is True and active["approval_date"] == "2026-09-01"
    assert active["expiry_date"] is None and active["cohort_cap"] is None  # CR-02: nothing else stored
    assert "hard copy" in after["attestation"]
    assert after["usage"] == {"studies": 0, "images": 0}
    for role in ("admin", "operator", "reviewer", "auditor"):
        assert clients[role].get("/api/ethics/approval").status_code == 403


def test_list_versions_carry_counts_only(staffed: Staffed) -> None:
    _, clients = staffed
    cust = clients["custodian"]
    raw = "DEMO-LISTVIEW-0001"
    r = cust.post(
        "/api/lists/STAFF_VIP", content=f"uhid\n{raw}\n".encode(), headers={"Content-Type": "text/csv"}
    )
    assert r.status_code == 200
    r = cust.get("/api/lists")
    assert r.status_code == 200 and raw not in r.text
    body = r.json()
    [v] = body["versions"]
    assert v["list_type"] == "STAFF_VIP" and v["rows"] == 1 and v["matched"] == 0
    assert body["last_import"]["STAFF_VIP"] == v["imported_at"] and "OPT_OUT" not in body["last_import"]
    assert clients["admin"].get("/api/lists").status_code == 403


def test_processing_switches_are_admin_only_audited_and_used_by_jobs(staffed: Staffed) -> None:
    station, clients = staffed
    admin = clients["admin"]
    view = admin.get("/api/settings").json()
    assert view["ocr_enabled"] is True and view["ner_enabled"] is True
    assert view["output_root"] == str(station.ctx.paths.output_root)
    assert view["date_mode"] == "shift" and view["date_mode_locked"] is False
    assert admin.put("/api/settings/processing", json={"ocr_enabled": "x"}).status_code == 422
    r = admin.put("/api/settings/processing", json={"ocr_enabled": False, "ner_enabled": True})
    assert r.status_code == 200 and r.json() == {"ocr_enabled": False, "ner_enabled": True}
    assert admin.get("/api/settings").json()["ocr_enabled"] is False
    with station.ctx.db.session() as s:
        assert processing.effective(s, True, True) == (False, True)
        events = list(audit.iter_events(s, audit.AuditFilter(action="settings.changed")))
    assert [e.target_id for e in events] == ["ocr_enabled"]
    both_on = {"ocr_enabled": True, "ner_enabled": True}
    assert clients["operator"].put("/api/settings/processing", json=both_on).status_code == 403
    assert (
        clients["custodian"].post("/api/ethics/approval", json={**APPROVAL, "password": GOOD}).status_code
        == 200
    )
    assert admin.get("/api/settings").json()["date_mode_locked"] is True


def test_input_roots_hint_for_new_job(staffed: Staffed, tmp_path: Path) -> None:
    """Phase 6 increment 2: GET /api/jobs/roots lists the approved roots and whether each is connected."""
    _, clients = staffed
    good = tmp_path / "approved_root"
    good.mkdir()
    assert (
        clients["admin"].put("/api/settings/input-roots", json={"input_roots": [str(good)]}).status_code
        == 200
    )
    for role in ("operator", "admin"):
        r = clients[role].get("/api/jobs/roots")
        assert r.status_code == 200, r.text
        assert r.json() == [{"path": str(good.resolve()), "connected": True}]
    assert clients["reviewer"].get("/api/jobs/roots").status_code == 403


def test_custodian_and_reviewer_list_every_job(staffed: Staffed, tmp_path: Path) -> None:
    """D-053: the Custodian and Reviewer list jobs (IDs, status, counts) to reach the skip spot-check."""
    station, clients = staffed
    good = tmp_path / "approved_root"
    (good / "s1").mkdir(parents=True)
    write_study(good / "s1", 1)
    assert (
        clients["admin"].put("/api/settings/input-roots", json={"input_roots": [str(good)]}).status_code
        == 200
    )
    job = clients["operator"].post("/api/jobs/folder", json={"path": str(good)})
    assert job.status_code == 202, job.text
    custodian = station.login("custodian1")
    for c in (custodian, clients["reviewer"], clients["admin"], clients["operator"]):
        assert [j["job_id"] for j in c.get("/api/jobs").json()] == [job.json()["job_id"]]
    assert clients["auditor"].get("/api/jobs").status_code == 403
