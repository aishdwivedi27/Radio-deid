"""Licensee register, re-identification tests, breach log and release configuration over the API (SPEC
§13.2-§13.3, §13.7, §14). TR-LIC-01, TR-LIC-02, TR-LIC-04, TR-LIC-05, TR-REID-02, TR-REID-03, TR-BRCH-01,
TR-BRCH-02, TR-SGS-02, TR-GATE-03; T18.

Custodian-only writes (licensees, re-identification results, release config, the release pause); the
breach log is kept by Admin or Custodian; audit events carry IDs, field names and numbers, never free text.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from fastapi.testclient import TestClient

from app.services.governance import breaches as breach_svc
from app.services.governance import reid_tests as reid_svc
from tests.api.conftest import Station

Staffed = tuple[Station, dict[str, TestClient]]
TODAY = dt.date.today()


def _events(clients: dict[str, TestClient], action: str) -> list[dict[str, Any]]:
    rows = clients["auditor"].get("/api/audit", params={"action": action, "limit": 1000}).json()
    items = rows["events"] if isinstance(rows, dict) else rows
    items = sorted(items, key=lambda e: e["id"])  # oldest first (the view lists newest first)
    return [{**e, "details": json.loads(e["details_json"] or "{}")} for e in items]


def _day(offset: int) -> str:
    return (TODAY + dt.timedelta(days=offset)).isoformat()


def _licensee(lid: str, **kw: Any) -> dict[str, Any]:
    body = {
        "id": lid,
        "legal_name": "Synthetic Research Labs Pvt Ltd",
        "type": "licensee",
        "channel": "direct",
        "purpose": "Model training (synthetic test)",
        "dac_approval_ref": "DAC-TEST-01",
        "dac_approval_date": _day(-30),
        "licence_ref": "LIC-TEST-01",
        "licence_start": _day(-30),
        "licence_expiry": _day(365),
    }
    return {**body, **kw}


def test_t18_k_below_five_is_rejected(staffed: Staffed) -> None:  # T18, TR-SGS-02, TR-GATE-03
    _, c = staffed
    for role in ("admin", "custodian", "reviewer"):
        got = c[role].get("/api/settings/release").json()
        assert got == {"k_min": 5, "optout_freshness_days": 30, "review_mode": "every_record"}
    r = c["custodian"].put("/api/settings/release", json={"k_min": 4})
    assert r.status_code == 422 and r.json()["error"] == "k_min"
    assert c["custodian"].put("/api/settings/release", json={"optout_freshness_days": 0}).status_code == 422
    assert c["custodian"].get("/api/settings/release").json()["k_min"] == 5  # nothing changed
    assert _events(c, "release_config.changed") == []
    assert c["reviewer"].put("/api/settings/release", json={"k_min": 6}).status_code == 403
    assert c["admin"].put("/api/settings/release", json={"k_min": 6}).status_code == 403
    r = c["custodian"].put("/api/settings/release", json={"k_min": 7, "optout_freshness_days": 14})
    assert r.status_code == 200 and (r.json()["k_min"], r.json()["optout_freshness_days"]) == (7, 14)
    [ev] = _events(c, "release_config.changed")
    assert ev["details"] == {
        "k_min": {"from": 5, "to": 7},
        "optout_freshness_days": {"from": 30, "to": 14},
    }
    assert c["custodian"].put("/api/settings/release", json={"k_min": 5}).json()["k_min"] == 5


def test_licensee_register_custodian_only(staffed: Staffed) -> None:  # TR-LIC-01, TR-LIC-02, TR-LIC-04
    _, c = staffed
    cus = c["custodian"]
    r = cus.post("/api/licensees", json=_licensee("LAB-01"))
    assert r.status_code == 201, r.text
    lic = r.json()
    assert lic["licence_status"] == "active" and lic["first_release_at"] is None
    assert lic["dac_approval_ref"] == "DAC-TEST-01"
    for role in ("admin", "reviewer"):  # read for release preparation, never write (TR-LIC-02)
        assert c[role].get("/api/licensees/LAB-01").json()["id"] == "LAB-01"
        assert c[role].post("/api/licensees", json=_licensee("LAB-02")).status_code == 403
        assert c[role].put("/api/licensees/LAB-01", json=_licensee("LAB-01")).status_code == 403
    for role in ("operator", "auditor"):
        assert c[role].get("/api/licensees").status_code == 403
    assert cus.post("/api/licensees", json=_licensee("LAB-01")).status_code == 409
    bad = [
        _licensee("lab-lower"),
        _licensee("X"),
        _licensee("LAB-03", type="reseller"),
        _licensee("LAB-03", channel="email"),
        _licensee("LAB-03", dac_approval_date=None),
        _licensee("LAB-03", licence_start=_day(10), licence_expiry=_day(5)),
        _licensee("LAB-03", legal_name="  "),
    ]
    for body in bad:
        assert cus.post("/api/licensees", json=body).status_code == 422, body
    update = {k: v for k, v in _licensee("LAB-01", ec_notified_date=_day(-1)).items() if k != "id"}
    r = cus.put("/api/licensees/LAB-01", json=update)
    assert r.status_code == 200 and r.json()["ec_notified_date"] == _day(-1)
    assert cus.put("/api/licensees/NO-SUCH", json=update).status_code == 404
    events = _events(c, "licensee.changed")
    assert [e["details"]["op"] for e in events] == ["created", "updated"]
    assert events[1]["details"]["fields"] == ["ec_notified_date"]
    assert "Synthetic Research Labs" not in json.dumps(events)  # names of fields, never values


def test_licence_expiry_reminders(staffed: Staffed) -> None:  # TR-LIC-05
    _, c = staffed
    cus = c["custodian"]
    cus.post("/api/licensees", json=_licensee("OLD-1", licence_start=_day(-400), licence_expiry=_day(-1)))
    cus.post("/api/licensees", json=_licensee("SOON-1", licence_expiry=_day(10)))
    cus.post("/api/licensees", json=_licensee("FINE-1"))
    cus.post("/api/licensees", json=_licensee("NONE-1", licence_ref=None, licence_expiry=None))
    body = c["admin"].get("/api/licensees").json()
    status = {i["id"]: i["licence_status"] for i in body["items"]}
    assert status == {"FINE-1": "active", "NONE-1": "no_licence", "OLD-1": "expired", "SOON-1": "expiring"}
    assert {r["id"]: r["days_to_expiry"] for r in body["reminders"]} == {"OLD-1": -1, "SOON-1": 10}


def _reid(**kw: Any) -> dict[str, Any]:
    body = {
        "modality": "MR",
        "tester": "Synthetic Red Team",
        "tested_on": _day(-1),
        "method": "Face reconstruction from volume; linkage attempt",
        "cases_attempted": 50,
        "cases_reidentified": 0,
        "notes": "Synthetic test run",
    }
    return {**body, **kw}


def test_reid_results_and_g6_block(staffed: Staffed) -> None:  # TR-REID-02, TR-REID-03
    station, c = staffed
    cus = c["custodian"]
    r = cus.post("/api/reid-tests", json=_reid(cases_reidentified=2))
    assert r.status_code == 201 and r.json()["result"] == "fail"
    assert cus.post("/api/reid-tests", json=_reid(modality="CT")).json()["result"] == "pass"
    view = c["reviewer"].get("/api/reid-tests").json()
    assert {m: v["result"] for m, v in view["by_modality"].items()} == {"CT": "pass", "MR": "fail"}
    with station.ctx.db.session() as s:
        assert reid_svc.passed_modalities(s) == {"CT"}  # a fail blocks G6 for MR
    assert cus.post("/api/reid-tests", json=_reid(tested_on=_day(0))).json()["result"] == "pass"
    with station.ctx.db.session() as s:
        assert reid_svc.passed_modalities(s) == {"CT", "MR"}  # a later pass after remediation
    for body in (
        _reid(cases_reidentified=60),
        _reid(cases_attempted=0, cases_reidentified=0),
        _reid(modality="mri"),
        _reid(tested_on=_day(1)),
        _reid(tester=" "),
    ):
        assert cus.post("/api/reid-tests", json=body).status_code == 422, body
    assert cus.post("/api/reid-tests", json=_reid(release_id="R000000000000")).status_code == 404
    for role in ("admin", "reviewer"):
        assert c[role].post("/api/reid-tests", json=_reid()).status_code == 403
    events = _events(c, "reid.recorded")
    assert [e["details"]["result"] for e in events] == ["fail", "pass", "pass"]
    assert "Synthetic test run" not in json.dumps(events) and "Red Team" not in json.dumps(events)


def _breach(hours_ago: float, **kw: Any) -> dict[str, Any]:
    at = dt.datetime.now().astimezone() - dt.timedelta(hours=hours_ago)
    return {"discovered_at": at.isoformat(), "description": "Synthetic drill: misdirected export", **kw}


def test_breach_log_countdown_and_pause(staffed: Staffed) -> None:  # TR-BRCH-01, TR-BRCH-02
    station, c = staffed
    adm, cus = c["admin"], c["custodian"]
    cus.post("/api/licensees", json=_licensee("LAB-01"))
    r = adm.post("/api/breaches", json=_breach(10, affected_licensee_ids=["LAB-01"]))
    assert r.status_code == 201, r.text
    b = r.json()
    assert 61.5 <= b["hours_left"] <= 62.1 and not b["overdue"] and b["state"] == "open"
    assert b["affected"] == {"licensee_ids": ["LAB-01"], "release_ids": []}
    late = cus.post("/api/breaches", json=_breach(80)).json()
    assert late["overdue"] and late["hours_left"] < 0
    assert adm.post("/api/breaches", json=_breach(-2)).status_code == 422  # in the future
    assert adm.post("/api/breaches", json=_breach(1, affected_licensee_ids=["NOPE-1"])).status_code == 422
    assert adm.post("/api/breaches", json=_breach(1, description=" ")).status_code == 422
    for role in ("operator", "reviewer", "auditor"):
        assert c[role].get("/api/breaches").status_code == 403
    r = adm.post(f"/api/breaches/{b['id']}/ec-notified", json={})
    assert r.status_code == 200 and r.json()["hours_left"] is None and r.json()["ec_notified_at"]
    assert adm.post(f"/api/breaches/{b['id']}/ec-notified", json={}).status_code == 409
    # pause: Custodian only; while paused, every export is refused (gate pre-check in increment 4)
    assert adm.post(f"/api/breaches/{b['id']}/pause", json={"paused": True}).status_code == 403
    assert cus.post(f"/api/breaches/{b['id']}/pause", json={"paused": True}).json()["releases_paused"]
    assert adm.get("/api/breaches").json()["releases_paused"] is True
    assert breach_svc.releases_paused(station.ctx)
    r = adm.post(f"/api/breaches/{b['id']}/close", json={"statutory_notes": "Synthetic drill closed"})
    assert r.status_code == 200 and r.json()["state"] == "closed" and not r.json()["releases_paused"]
    assert not breach_svc.releases_paused(station.ctx)
    assert cus.post(f"/api/breaches/{b['id']}/pause", json={"paused": True}).status_code == 409
    assert adm.post(f"/api/breaches/{b['id']}/close", json={}).status_code == 409
    assert adm.post("/api/breaches/999999/close", json={}).status_code == 404
    for action in ("breach.opened", "breach.ec_notified", "breach.paused", "breach.closed"):
        assert _events(c, action), action
    assert _events(c, "breach.closed")[0]["details"]["pause_lifted"] is True
    every = json.dumps([_events(c, a) for a in ("breach.opened", "breach.closed")])
    assert "misdirected" not in every and "drill closed" not in every  # no free text in the audit log
