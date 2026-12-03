"""Withdraw a finalised record for a de-identification defect, under an open breach (INCIDENT_RUNBOOK Step 4;
D-061). TR-WDR-01..03, TR-ROLE-01, TR-SEC-03, TR-BRCH-01.

Custodian only, password typed again, open breach required; the record leaves the list, its folder moves
to ``app_data/withdrawn/``, one ``DEFECT`` row (no list version) is appended to withdrawals.jsonl/.csv,
records.jsonl is untouched, and retention keeps the folder until the breach is closed.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
from pathlib import Path
from typing import Any

from app.services.maintenance import retention
from app.store.models.audit import AuditEvent
from tests.api.conftest import BAD_GUESS
from tests.deid.helpers import write_study
from tests.review.conftest import Site, approve, pending_ids, start_job
from tests.services.conftest import add_image


def _study(site: Site, name: str) -> Path:
    folder = site.inbox / name / "s"
    write_study(folder, n=1, patient_id=f"DEMO-W-{name}", accession=f"ACC-W-{name}", name="Rao^Kiran")
    return folder


def _finalise(site: Site, name: str) -> tuple[str, Path]:
    folder = _study(site, name)
    before = set(pending_ids(site))
    start_job(site, folder.parent)
    [rid] = set(pending_ids(site)) - before
    assert approve(site.clients["reviewer"], rid).status_code == 200
    return rid, folder


def _open_breach(site: Site) -> int:
    at = (dt.datetime.now().astimezone() - dt.timedelta(hours=1)).isoformat()
    body = {"discovered_at": at, "description": "Synthetic drill: name left in a report"}
    r = site.clients["custodian"].post("/api/breaches", json=body)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _withdraw(
    site: Site, rid: str, breach_id: int, password: str | None = None, role: str = "custodian"
) -> Any:
    pw = password if password is not None else site.station.passwords["custodian1"]
    return site.clients[role].post(
        f"/api/records/{rid}/withdraw", json={"breach_id": breach_id, "password": pw}
    )


def test_custodian_withdraws_under_an_open_breach(site: Site) -> None:
    a, _ = _finalise(site, "a")
    b, _ = _finalise(site, "b")
    records_before = (site.data / "output" / "records.jsonl").read_bytes()
    for role in ("admin", "operator", "reviewer", "auditor"):
        assert _withdraw(site, a, 1, role=role).status_code == 403
    assert _withdraw(site, a, 99).json()["error"] == "breach_id"  # no breach yet
    bid = _open_breach(site)
    assert _withdraw(site, a, bid, password=BAD_GUESS).json()["error"] == "reauth_invalid"
    r = _withdraw(site, a, bid)
    assert r.status_code == 200, r.text
    assert r.json() == {"record_id": a, "status": "withdrawn", "reason": "DEFECT", "breach": f"BR-{bid}",
                        "rows_appended": 2}  # fmt: skip
    view = site.clients["reviewer"]
    assert [i["record_id"] for i in view.get("/api/records").json()["items"]] == [b]
    assert view.get(f"/api/records/{a}").json()["badge"]["status"] == "withdrawn"
    assert not (site.data / "output" / "records" / a).exists()
    assert (site.data / "app_data" / "withdrawn" / a).is_dir()
    assert (site.data / "output" / "records.jsonl").read_bytes() == records_before
    rows = view.get("/api/downloads/withdrawals.json").json()
    assert [(w["record_id"], w["reason"], w["list_version"]) for w in rows] == [(a, "DEFECT", None)]
    text = view.get("/api/downloads/withdrawals.csv").text
    [row] = list(csv.DictReader(io.StringIO(text)))
    assert (row["record_id"], row["reason"], row["list_version"]) == (a, "DEFECT", "")
    with site.ctx.db.session() as s:
        ev = s.query(AuditEvent).filter(AuditEvent.action == "record.withdrawn").one()
        assert ev.target_id == a and f"BR-{bid}" in ev.details_json and "Rao" not in ev.details_json
    assert _withdraw(site, a, bid).json()["error"] == "already_withdrawn"
    assert _withdraw(site, "S0000000000AB", bid).status_code == 404


def test_closed_breach_and_pending_version_are_refused(site: Site) -> None:
    a, folder = _finalise(site, "a")
    bid = _open_breach(site)
    new = site.inbox / "a2" / "s"
    new.mkdir(parents=True)
    add_image(folder, 5, prefix="NEW")
    (folder / "NEW0005").rename(new / "NEW0005")
    start_job(site, new.parent)  # version 2 now waits for review
    assert _withdraw(site, a, bid).json()["error"] == "record_busy"
    assert site.clients["custodian"].post(f"/api/breaches/{bid}/close", json={}).status_code == 200
    b, _ = _finalise(site, "b")
    assert _withdraw(site, b, bid).json()["error"] == "breach_closed"


def test_retention_keeps_the_folder_until_the_breach_is_closed(site: Site) -> None:
    a, _ = _finalise(site, "a")
    bid = _open_breach(site)
    assert _withdraw(site, a, bid).status_code == 200
    later = dt.datetime.now().astimezone() + dt.timedelta(days=400)
    assert retention.purge(site.ctx, later)["withdrawn"] == []
    assert (site.data / "app_data" / "withdrawn" / a).is_dir()
    assert site.clients["custodian"].post(f"/api/breaches/{bid}/close", json={}).status_code == 200
    assert retention.purge(site.ctx, later)["withdrawn"] == [a]
