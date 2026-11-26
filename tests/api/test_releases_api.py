"""Release routes over HTTP (SPEC §13.3, §13.4). TR-GATE-01, TR-REL-01; the package itself is tested at
service level in ``tests/release``.

A failed gate answers 409 with the full gate report in the body and writes nothing; only Admin and
Reviewer reach the routes; request shapes are checked before the gate runs.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.api.conftest import Station

LICENSEE = {
    "legal_name": "Synthetic Research Labs",
    "type": "licensee",
    "channel": "direct",
    "dac_approval_ref": "DAC-1",
    "dac_approval_date": "2026-01-01",
    "licence_start": "2026-01-01",
    "licence_expiry": "2030-01-01",
}


def test_gate_failure_returns_report_and_writes_nothing(
    staffed: tuple[Station, dict[str, TestClient]],
) -> None:
    st, c = staffed
    r = c["custodian"].post("/api/licensees", json={"id": "LAB-01", **LICENSEE})
    assert r.status_code == 201, r.text
    r = c["reviewer"].post("/api/releases", json={"export_type": "release", "licensee_id": "LAB-01"})
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["error"] == "gate_failed"
    gate = {g["check"]: g["result"] for g in body["gate"]}
    assert set(gate) == {f"G{i}" for i in range(1, 12)}
    assert gate["G1"] == "fail"  # pre-approval: no ethics approval recorded
    assert body["counts"]["records"] == 0
    assert c["admin"].get("/api/releases").json() == []
    assert c["reviewer"].get("/api/releases/R000000000000/download").status_code == 404
    events = c["auditor"].get("/api/audit", params={"action": "gate.failed"}).json()
    items = events["events"] if isinstance(events, dict) else events
    assert len(items) == 1


def test_request_shapes_and_roles(staffed: tuple[Station, dict[str, TestClient]]) -> None:
    _, c = staffed
    bad = [
        {"export_type": "bulk", "licensee_id": "LAB-01"},
        {"export_type": "release", "licensee_id": "LAB-01", "record_ids": ["not-an-id"]},
        {"export_type": "reid_sample", "licensee_id": "LAB-01", "sample_size": 10, "modality": "CR"},
    ]
    for body in bad:
        assert c["reviewer"].post("/api/releases", json=body).status_code == 422, body
    ok = {"export_type": "release", "licensee_id": "LAB-01"}
    for role in ("operator", "custodian", "auditor"):
        assert c[role].post("/api/releases", json=ok).status_code == 403, role
    assert c["reviewer"].get("/api/releases/not-an-id").status_code == 422
    assert c["reviewer"].post("/api/releases", json={**ok, "licensee_id": "NO-SUCH"}).status_code == 404
