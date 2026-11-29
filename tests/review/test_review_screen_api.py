"""Phase 6 increment 3: what the review screens read (SPEC §6.3). TR-REV-01..05, TR-ROLE-04.

GET /api/pending/options (reasons and finding categories), and on the queue and record: whether separation
of duties blocks this reviewer (own job) and which images this reviewer opened at full size. Synthetic only.
"""

from __future__ import annotations

from app.deid.schemas import load_finding_categories
from app.services.review.decide import EXCLUDE_REASONS, REJECT_REASONS
from tests.deid.helpers import write_study
from tests.review.conftest import Site, pending_ids, start_job


def _record(site: Site, name: str, role: str) -> str:
    folder = site.inbox / name
    write_study(folder / "s", n=2, patient_id=f"DEMO-S-{name}", accession=f"ACC-{name}", name="Rao^Kiran")
    start_job(site, folder, role)
    seen = site.extra.setdefault("seen", set())
    [rid] = [r for r in pending_ids(site) if r not in seen]
    seen.add(rid)
    return rid


def test_options_list_the_codes_approve_accepts(site: Site) -> None:
    for role in ("reviewer", "operator", "admin"):
        r = site.clients[role].get("/api/pending/options")
        assert r.status_code == 200, r.text
    body = r.json()
    assert [o["code"] for o in body["reject_reasons"]] == list(REJECT_REASONS)
    assert [o["code"] for o in body["exclude_reasons"]] == list(EXCLUDE_REASONS)
    codes = [c["code"] for c in load_finding_categories()["categories"]]
    assert [c["code"] for c in body["finding_categories"]] == codes
    assert all(o["label"] for o in body["reject_reasons"] + body["exclude_reasons"])
    assert site.clients["auditor"].get("/api/pending/options").status_code == 403


def test_self_review_blocked_follows_the_job_starter(site: Site) -> None:
    own = _record(site, "own", "admin")  # the admin started this job
    other = _record(site, "other", "operator")
    admin, reviewer = site.clients["admin"], site.clients["reviewer"]
    by_id = {p["record_id"]: p for p in admin.get("/api/pending").json()}
    assert by_id[own]["self_review_blocked"] is True and by_id[other]["self_review_blocked"] is False
    assert admin.get(f"/api/pending/{own}").json()["self_review_blocked"] is True
    assert reviewer.get(f"/api/pending/{own}").json()["self_review_blocked"] is False
    assert admin.put("/api/settings/separation-of-duties", json={"enabled": False}).status_code == 200
    assert admin.get(f"/api/pending/{own}").json()["self_review_blocked"] is False


def test_viewed_full_lists_this_reviewers_full_size_views(site: Site) -> None:
    rid = _record(site, "views", "operator")
    reviewer, admin = site.clients["reviewer"], site.clients["admin"]
    detail = reviewer.get(f"/api/pending/{rid}").json()
    assert detail["viewed_full"] == []
    first = detail["images"][0]
    assert reviewer.get(first["url"]).status_code == 200  # a thumbnail is not a full-size view
    assert reviewer.get(f"/api/pending/{rid}").json()["viewed_full"] == []
    assert reviewer.get(first["full_url"]).status_code == 200
    assert reviewer.get(f"/api/pending/{rid}").json()["viewed_full"] == [first["image_id"]]
    assert admin.get(f"/api/pending/{rid}").json()["viewed_full"] == []  # per reviewer
