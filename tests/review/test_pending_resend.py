"""A study brought again while its record waits for review (owner decision D3, 25 Nov 2026; D-041).
TR-ING-03, TR-ELIG-12, TR-REV-01; criterion 5, T35.

The later job skips it as ALREADY_PENDING_REVIEW with a link to the waiting record; the waiting version is
untouched; other studies of that job go on to review; once the waiting record is finalised, the same new
images make version 2.
"""

from __future__ import annotations

from app.store.models.records import Image, RecordVersion
from tests.deid.helpers import write_study
from tests.jobs.conftest import sse
from tests.review.conftest import Site, approve, pending_ids, start_job
from tests.services.conftest import add_image


def _snapshot(site: Site, rid: str) -> tuple[list[tuple[int, str, str]], int]:
    with site.ctx.db.session() as s:
        vers = [(v.version, v.state, v.row_json) for v in s.query(RecordVersion).filter_by(record_id=rid)]
        return vers, s.query(Image).filter_by(record_id=rid).count()


def test_resent_study_is_skipped_with_a_link(site: Site) -> None:
    a, b = site.inbox / "a", site.inbox / "b"
    write_study(a / "x", n=2, patient_id="DEMO-P-x", accession="ACC-PX", name="Rao^Kiran")
    start_job(site, a)
    [rid] = pending_ids(site)
    before = _snapshot(site, rid)
    (b / "x").mkdir(parents=True)
    add_image(a / "x", 3, prefix="NEW")
    (a / "x" / "NEW0003").rename(b / "x" / "NEW0003")  # a new image of the waiting study
    write_study(b / "z", n=1, patient_id="DEMO-P-z", accession="ACC-PZ", name="Iyer^Mala")
    job = start_job(site, b)
    body = site.clients["operator"].get(f"/api/jobs/{job}").json()
    assert body["balanced"] and body["counts"]["awaiting_review"] == 1 and body["counts"]["excluded"] == 1
    assert body["by_reason"] == {"ALREADY_PENDING_REVIEW": 1}
    assert body["pending_review"] == [{"record_id": rid, "version": 1, "link": f"/api/pending/{rid}"}]
    assert _snapshot(site, rid) == before  # the waiting version is untouched
    skipped = [d for k, d, _ in sse(site.clients["operator"], job) if k == "record_skipped"]
    [ev] = skipped
    want = {"record_id": rid, "reason": "ALREADY_PENDING_REVIEW", "version": 1, "link": f"/api/pending/{rid}"}
    assert {k: ev[k] for k in want} == want
    recon = site.clients["reviewer"].get(f"/api/jobs/{job}/reconciliation.csv").text
    assert f"{rid} already pending review: /api/pending/{rid}" in recon
    assert len(pending_ids(site)) == 2  # the other study went on to review
    # once the waiting record is finalised, the same new image makes version 2
    assert approve(site.clients["reviewer"], rid).status_code == 200
    start_job(site, b)
    d = site.clients["reviewer"].get(f"/api/pending/{rid}").json()
    assert d["version"] == 2 and len(d["append_preview"]["images"]["json"]) == 1
