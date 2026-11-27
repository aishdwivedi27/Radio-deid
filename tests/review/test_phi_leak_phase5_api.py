"""T20 PHI leak test over the Phase 5 API (CLAUDE.md rules 1, 2, 9; SPEC §5.4, §7, §14). TR-SEC-02, TR-REV-01,
TR-QA-02, TR-ECR-01.

The sample inbox (planted Indian names, UHIDs, accession numbers, dates of birth, phone numbers,
addresses, doctor and institution names) is processed with OCR and NER on, then every record is approved
over the API. Every Phase 5 body is scanned: the review actions, the records list and details, the nine
downloads, the registers, a refused release (gate report), the EC annual report zip, the audit list and
CSV export, the captured logs, and every file under ``output/`` and ``app_data/`` outside ``secure/``.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from app.services.jobs import run
from tests.deid.test_phi_leak_core import PLANTED, _leaks, _original_uids
from tests.jobs.conftest import folder_files, upload
from tests.jobs.test_phi_leak_jobs import _files_blob
from tests.review.conftest import Site, approve, pending_ids


def _zip_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "\n".join(n + "\n" + z.read(n).decode("utf-8") for n in z.namelist())


def test_t20_phase5_api_bodies_downloads_reports_logs(
    site: Site, sample_inbox: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:  # T20
    caplog.set_level("DEBUG")
    monkeypatch.setattr(run, "OCR_ENABLED", True)
    monkeypatch.setattr(run, "NER_ENABLED", True)
    op, rev, cus, aud, admin = (
        site.clients[r] for r in ("operator", "reviewer", "custodian", "auditor", "admin")
    )
    assert upload(op, folder_files(sample_inbox)).status_code == 202
    site.run()
    bodies: list[str] = []
    for rid in pending_ids(site):
        r = approve(rev, rid)
        assert r.status_code == 200, r.text
        bodies.append(r.text)
    listing = aud.get("/api/records")
    assert listing.status_code == 200
    bodies.append(listing.text)
    items = listing.json()["items"]
    assert len(items) == 4
    for item in items:
        bodies.append(aud.get(f"/api/records/{item['record_id']}").text)
    for kind in ("records", "images", "withdrawals"):
        for fmt in ("csv", "jsonl", "json"):
            r = aud.get(f"/api/downloads/{kind}.{fmt}")
            assert r.status_code == 200, (kind, fmt)
            bodies.append(r.text)
    bodies += [cus.get(path).text for path in ("/api/licensees", "/api/reid-tests", "/api/breaches")]
    refused = rev.post("/api/releases", json={"export_type": "release", "licensee_id": "NO-SUCH"})
    bodies.append(refused.text)
    ec = cus.get("/api/reports/ec-annual")
    assert ec.status_code == 200
    bodies.append(_zip_text(ec.content))
    bodies += [aud.get("/api/audit", params={"limit": 500}).text, aud.get("/api/audit/export.csv").text]
    bodies.append(json.dumps(admin.get("/api/records", params={"withdrawn": True}).json()))
    needles = PLANTED + _original_uids(sample_inbox)
    assert _leaks("\n".join(bodies), needles) == []
    assert _leaks(caplog.text, needles) == []
    assert _leaks(_files_blob(site), needles) == []
