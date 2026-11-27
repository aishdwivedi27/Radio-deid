"""EC annual report over HTTP (SPEC §14). TR-ECR-01; contents are tested on the cohort in
``tests/release/test_ec_report.py``.

Custodian and Auditor get a zip with ``ec_annual.csv`` and ``ec_annual.md``; other roles get 403; a bad
range is 422; each export is audited ``export.created`` with type ``ec_report``.
"""

from __future__ import annotations

import io
import json
import zipfile

from fastapi.testclient import TestClient

from tests.api.conftest import Station

URL = "/api/reports/ec-annual"


def test_zip_roles_range_and_audit(staffed: tuple[Station, dict[str, TestClient]]) -> None:
    _, c = staffed
    for role in ("custodian", "auditor"):
        r = c[role].get(URL, params={"from": "2026-01-01", "to": "2026-12-31"})
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/zip"
        assert 'filename="ec_annual_2026-01-01_2026-12-31.zip"' in r.headers["content-disposition"]
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            assert sorted(z.namelist()) == ["ec_annual.csv", "ec_annual.md"]
            assert z.read("ec_annual.csv").decode().startswith("section,category,ref_id,")
            assert "Ethics approval: none recorded" in z.read("ec_annual.md").decode()
    assert c["auditor"].get(URL).status_code == 200  # default: the twelve months ending today
    for role in ("admin", "operator", "reviewer"):
        assert c[role].get(URL).status_code == 403, role
    assert c["auditor"].get(URL, params={"from": "2026-02-01", "to": "2026-01-01"}).status_code == 422
    assert c["auditor"].get(URL, params={"from": "not-a-date"}).status_code == 422
    rows = c["auditor"].get("/api/audit", params={"action": "export.created", "limit": 50}).json()
    reports = [e for e in rows if e["target_type"] == "ec_report"]
    assert len(reports) == 3
    assert {json.loads(e["details_json"])["type"] for e in reports} == {"ec_report"}
