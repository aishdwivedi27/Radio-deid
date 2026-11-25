"""Retention purge (SPEC §4; owner decision D2, 25 Nov 2026): rejected work copies and withdrawn folders
older than ``retention_days`` are deleted once a day, audited ``retention.purged``. Admin setting."""

from __future__ import annotations

import datetime as dt
import json

from app.services.maintenance import retention
from app.services.records.withdraw import add_flags
from app.store.models.records import Record
from app.worker.runner import Worker
from tests.deid.helpers import write_study
from tests.review.conftest import Site, approve, audit_actions, pending_ids, start_job

NOW = dt.datetime.now().astimezone()


def _two(site: Site) -> tuple[str, str]:
    folder = site.inbox / "ret"
    write_study(folder / "a", n=1, patient_id="DEMO-T-a", accession="ACC-TA", name="Rao^Kiran")
    write_study(folder / "b", n=1, patient_id="DEMO-T-b", accession="ACC-TB", name="Iyer^Mala")
    start_job(site, folder)
    a, b = pending_ids(site)
    return a, b


def test_purge_after_retention_days(site: Site) -> None:
    rejected, kept = _two(site)
    rev = site.clients["reviewer"]
    r = rev.post(f"/api/pending/{rejected}/reject", json={"version": 1, "reason_code": "non_diagnostic"})
    assert r.status_code == 200
    assert approve(rev, kept).status_code == 200
    with site.ctx.db.session() as s:
        code = s.get(Record, kept).patient_code
    assert add_flags(site.ctx, "OPT_OUT", [(code, None, None)], site.station.ids["custodian1"]).withdrawn == [
        kept
    ]
    rej, wd = site.ctx.paths.rejected_root / rejected / "v1", site.ctx.paths.withdrawn_dir / kept
    assert rej.is_dir() and wd.is_dir()
    early = retention.purge(site.ctx, NOW + dt.timedelta(days=6))
    assert early["rejected"] == [] and early["withdrawn"] == [] and rej.is_dir() and wd.is_dir()
    assert "retention.purged" not in audit_actions(site)
    out = retention.purge(site.ctx, NOW + dt.timedelta(days=8))
    assert out == {"retention_days": 7, "rejected": [f"{rejected}/v1"], "withdrawn": [kept]}
    assert not rej.exists() and not (site.ctx.paths.rejected_root / rejected).exists() and not wd.exists()
    assert (site.ctx.paths.output_root / "withdrawals.jsonl").is_file()  # never touched
    events = site.clients["auditor"].get("/api/audit", params={"action": "retention.purged"}).json()
    assert len(events) == 1 and "Rao" not in json.dumps(events)


def test_setting_and_daily_tick(site: Site) -> None:
    admin = site.clients["admin"]
    assert admin.put("/api/settings/retention", json={"retention_days": 0}).status_code == 422
    assert (
        site.clients["reviewer"].put("/api/settings/retention", json={"retention_days": 9}).status_code == 403
    )
    assert admin.put("/api/settings/retention", json={"retention_days": 9}).json() == {"retention_days": 9}
    assert admin.get("/api/settings").json()["retention_days"] == 9
    rejected, _ = _two(site)
    site.clients["reviewer"].post(
        f"/api/pending/{rejected}/reject", json={"version": 1, "reason_code": "image_quality"}
    )
    assert retention.tick(site.ctx, NOW + dt.timedelta(days=8)) is True  # 8 < 9 days: nothing deleted
    assert (site.ctx.paths.rejected_root / rejected / "v1").is_dir()
    assert retention.tick(site.ctx, NOW + dt.timedelta(days=8, hours=23)) is False  # once a day
    assert retention.tick(site.ctx, NOW + dt.timedelta(days=10)) is True
    assert not (site.ctx.paths.rejected_root / rejected).exists()
    worker = Worker(site.ctx)
    worker._housekeeping()  # the worker calls it; a second call within a minute is skipped
    assert worker._next_housekeeping > 0
