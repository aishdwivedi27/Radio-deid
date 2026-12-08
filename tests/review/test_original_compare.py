"""Compare with the original in OHIF local-file mode (owner, D-072). TR-REV-05, TR-ROLE-01.

Reviewer and Custodian get a link to OHIF's /localbasic page and the folder holding the record's
originals; the server never sends an original file; the /local and /localbasic pages need a live original
link (a viewer link is not one); the opening is audited with IDs only; a missing folder gives a clear 409.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.api.viewer_app import create_viewer_app
from tests.deid.helpers import write_study
from tests.jobs.conftest import folder_files, upload
from tests.review.conftest import Site, approve, audit_actions, pending_ids, start_job
from tests.review.test_ohif_viewer import ohif  # noqa: F401 - fixture


def _record(site: Site) -> tuple[str, Path]:
    folder = site.inbox / "cmp"
    write_study(folder / "Rao Kiran 40Y", n=1, patient_id="DEMO-R-cmp", accession="ACC-cmp", name="Rao^Kiran")
    start_job(site, folder)
    [rid] = pending_ids(site)
    return rid, folder / "Rao Kiran 40Y"


def test_reviewer_gets_local_link_and_folder(site: Site, ohif: Path) -> None:  # noqa: F811
    rid, study_folder = _record(site)
    r = site.clients["reviewer"].post(f"/api/pending/{rid}/original")
    assert r.status_code == 200, r.text
    url = urlparse(r.json()["url"])
    assert (url.hostname, url.port, url.path) == ("127.0.0.1", site.ctx.settings.viewer_port, "/localbasic")
    assert Path(r.json()["folder"]).resolve() == study_folder.resolve()
    assert "record.original_viewed" in audit_actions(site)
    client = TestClient(create_viewer_app(site.ctx, ohif))
    token = parse_qs(url.query)["t"][0]
    page = client.get(f"/localbasic?t={token}")
    assert page.status_code == 200 and page.text == "<html>OHIF</html>"
    assert client.get(f"/data/{token}/study.json").status_code == 404  # never a way to the files


def test_local_page_needs_an_original_link(site: Site, ohif: Path) -> None:  # noqa: F811
    rid, _ = _record(site)
    client = TestClient(create_viewer_app(site.ctx, ohif))
    assert client.get("/local").status_code == 403
    assert client.get("/localbasic").status_code == 403
    assert client.get(f"/local?t={'x' * 43}").status_code == 403
    view = urlparse(site.clients["reviewer"].post(f"/api/pending/{rid}/viewer").json()["url"])
    study = parse_qs(view.query)["url"][0]
    pending_token = urlparse(study).path.split("/")[2]
    assert client.get(f"/localbasic?t={pending_token}").status_code == 403  # a viewer link is not enough


def test_roles_and_missing_folder(site: Site, ohif: Path) -> None:  # noqa: F811
    rid, study_folder = _record(site)
    assert site.clients["custodian"].post(f"/api/pending/{rid}/original").status_code == 200
    for role in ("operator", "auditor"):
        assert site.clients[role].post(f"/api/pending/{rid}/original").status_code == 403
    shutil.rmtree(study_folder)
    r = site.clients["reviewer"].post(f"/api/pending/{rid}/original")
    assert r.status_code == 409 and r.json()["error"] == "input_missing"


def test_approved_record_viewer_and_original(site: Site, ohif: Path) -> None:  # noqa: F811
    """D-073: an approved record opens in the viewer (its output files) and the original opens to compare."""
    rid, study_folder = _record(site)
    assert approve(site.clients["reviewer"], rid).status_code == 200
    r = site.clients["auditor"].post(f"/api/records/{rid}/viewer")  # records.view: de-identified output only
    assert r.status_code == 200, r.text
    study = parse_qs(urlparse(r.json()["url"]).query)["url"][0]
    client = TestClient(create_viewer_app(site.ctx, ohif))
    desc = client.get(urlparse(study).path)
    assert desc.status_code == 200
    [series] = desc.json()["studies"][0]["series"]
    [inst] = series["instances"]
    dcm = urlparse(inst["url"].removeprefix("dicomweb:")).path
    got = client.get(dcm)
    output = site.ctx.paths.records_dir / rid / Path(dcm).name
    assert got.status_code == 200 and got.content == output.read_bytes()
    o = site.clients["reviewer"].post(f"/api/records/{rid}/original")
    assert o.status_code == 200 and Path(o.json()["folder"]).resolve() == study_folder.resolve()
    assert site.clients["auditor"].post(f"/api/records/{rid}/original").status_code == 403
    assert audit_actions(site).count("record.original_viewed") == 1


def test_upload_job_opens_compare_without_a_folder(site: Site, ohif: Path, tmp_path: Path) -> None:  # noqa: F811
    """D-074: an uploaded study has no folder left; the compare page still opens and the reviewer picks the
    original from wherever it was uploaded from. No path is returned."""
    src = tmp_path / "src"
    write_study(src / "A", n=1, patient_id="DEMO-U-cmp", accession="ACC-Ucmp")
    assert upload(site.clients["operator"], folder_files(src)).status_code == 202
    site.run()
    [rid] = pending_ids(site)
    r = site.clients["reviewer"].post(f"/api/pending/{rid}/original")
    assert r.status_code == 200, r.text
    assert r.json()["folder"] is None and urlparse(r.json()["url"]).path == "/localbasic"
    assert "record.original_viewed" in audit_actions(site)
