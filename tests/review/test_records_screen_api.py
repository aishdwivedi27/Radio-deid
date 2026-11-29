"""Reads the Records screens need (SPEC §5.4, Phase 6 inc 4, D-055). TR-REV-01 (records side), TR-WDR-03.

``GET /api/records/filters`` lists the values present on finalised records (with category labels and the
reviewer's username), and ``GET /api/records/{rid}/image/{image_id}.png`` renders a finalised image from the
output folder: never a pending one, never another record's, never a withdrawn record's.
"""

from __future__ import annotations

from app.services.records.withdraw import add_flags
from tests.deid.helpers import write_study
from tests.review.conftest import Site, approve, pending_ids, start_job

PNG = b"\x89PNG\r\n\x1a\n"


def _finalise(site: Site, name: str, n: int = 1) -> str:
    folder = site.inbox / name / "s"
    write_study(folder, n=n, patient_id=f"DEMO-F-{name}", accession=f"ACC-F-{name}", name="Rao^Kiran")
    start_job(site, folder.parent)
    [rid] = pending_ids(site)
    assert approve(site.clients["reviewer"], rid).status_code == 200
    return rid


def test_filters_list_values_on_finalised_records(site: Site) -> None:
    assert site.clients["operator"].get("/api/records/filters").json()["modalities"] == []
    rid = _finalise(site, "a")
    view = site.clients["operator"]
    f = view.get("/api/records/filters").json()
    row = view.get(f"/api/records/{rid}").json()["versions"][-1]["row"]
    assert f["modalities"] == row["modalities"]
    assert f["body_parts"] == ([row["body_part"]] if row["body_part"] else [])
    assert f["finding_categories"] == [{"code": "NORMAL", "label": "No significant abnormality"}]
    assert f["reviewers"] == [{"user_id": row["qa"]["reviewer_id"], "username": "reviewer1"}]
    assert "Rao" not in str(f) and "DEMO-F" not in str(f)


def test_finalised_image_png(site: Site) -> None:
    rid = _finalise(site, "b", n=2)
    view = site.clients["auditor"]
    ids = view.get(f"/api/records/{rid}").json()["versions"][-1]["row"]["image_ids"]
    for image_id in ids:
        r = view.get(f"/api/records/{rid}/image/{image_id}.png")
        assert r.status_code == 200 and r.content.startswith(PNG)
    assert view.get(f"/api/records/{rid}/image/{ids[0]}.png", params={"full": True}).content.startswith(PNG)
    assert view.get(f"/api/records/{rid}/image/{rid}-0099-000001.png").status_code == 404
    other = _finalise(site, "c")
    assert view.get(f"/api/records/{other}/image/{ids[0]}.png").status_code == 404


def test_no_image_for_withdrawn_or_pending(site: Site) -> None:
    rid = _finalise(site, "d")
    view = site.clients["reviewer"]
    image_id = view.get(f"/api/records/{rid}").json()["versions"][-1]["row"]["image_ids"][0]
    folder = site.inbox / "e" / "s"
    write_study(folder, n=1, patient_id="DEMO-F-e", accession="ACC-F-e", name="Rao^Kiran")
    start_job(site, folder.parent)
    [pending] = pending_ids(site)
    assert view.get(f"/api/records/{pending}/image/{pending}-0001-000001.png").status_code == 404
    pc = view.get(f"/api/records/{rid}").json()["patient_code"]
    assert add_flags(site.ctx, "OPT_OUT", [(pc, None, None)], "u_custodian").withdrawn == [rid]
    assert view.get(f"/api/records/{rid}/image/{image_id}.png").status_code == 404
