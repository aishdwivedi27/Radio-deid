"""Local OHIF viewer for pending records (owner, D-071). TR-REV-05, TR-SEC-02.

A reviewer gets a link to the viewer server on 127.0.0.1; a random, short-lived token bound to one record
version gives OHIF that record's study description and de-identified pending files, and nothing else. The
description carries no original identifier; the opening is audited; the station's OHIF config names no
remote server; a missing viewer gives a clear 409.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest
from fastapi.testclient import TestClient

from app.api.viewer_app import CONFIG_JS, create_viewer_app
from app.services.records import viewer
from tests.deid.helpers import write_study
from tests.deid.test_phi_leak_core import _leaks
from tests.review.conftest import Site, audit_actions, pending_ids, start_job

NEEDLES = ["Kumar", "Rohit", "ACC-10231", "482177301192", "20260901", "SYNTHETIC-DEMO", "DemoVendor"]


@pytest.fixture
def ohif(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = tmp_path / "ohif"
    folder.mkdir()
    (folder / "index.html").write_text("<html>OHIF</html>", encoding="utf-8")
    (folder / "app.bundle.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setattr(viewer, "OHIF_DIR", folder)
    viewer.reset()
    yield folder
    viewer.reset()


def _record(site: Site) -> tuple[str, str]:
    folder = site.inbox / "ov"
    uid = write_study(folder / "s", n=2, patient_id="DEMO-UHID-482177301192", accession="ACC-10231",
                      name="Kumar^Rohit")  # fmt: skip
    start_job(site, folder)
    [rid] = pending_ids(site)
    return rid, uid


def _token(site: Site, rid: str) -> str:
    r = site.clients["reviewer"].post(f"/api/pending/{rid}/viewer")
    assert r.status_code == 200, r.text
    url = urlparse(r.json()["url"])
    assert (url.hostname, url.port, url.path) == (
        "127.0.0.1",
        site.ctx.settings.viewer_port,
        "/viewer/dicomjson",
    )
    study = urlparse(unquote(parse_qs(url.query)["url"][0]))
    assert study.netloc == url.netloc  # same origin: no cookie or cross-origin request
    return study.path.split("/")[2]


def test_link_study_and_files(site: Site, ohif: Path) -> None:
    rid, original_uid = _record(site)
    token = _token(site, rid)
    assert "record.viewer_opened" in audit_actions(site)
    client = TestClient(create_viewer_app(site.ctx, ohif))
    r = client.get(f"/data/{token}/study.json")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.headers["cross-origin-embedder-policy"] == "require-corp"
    [study] = r.json()["studies"]
    instances = [i for s in study["series"] for i in s["instances"]]
    assert len(instances) == study["NumInstances"] == 2 and study["PatientID"] != "DEMO-UHID-482177301192"
    assert _leaks(r.text, [*NEEDLES, original_uid]) == []  # de-identified files only
    image_id = instances[0]["url"].rsplit("/", 1)[1].removesuffix(".dcm")
    assert instances[0]["url"].startswith(f"dicomweb:http://127.0.0.1:{site.ctx.settings.viewer_port}/data/")
    f = client.get(f"/data/{token}/{image_id}.dcm")
    assert (
        f.status_code == 200
        and f.content == (site.ctx.paths.pending_root / rid / f"{image_id}.dcm").read_bytes()
    )
    assert client.get(f"/data/{'x' * 43}/study.json").status_code == 404  # unknown token
    assert client.get(f"/data/{token}/{rid}-0001-000999.dcm").status_code == 404  # not in the record
    viewer.reset()
    assert client.get(f"/data/{token}/study.json").status_code == 404  # tokens end with the process


def test_static_files_and_station_config(site: Site, ohif: Path) -> None:
    client = TestClient(create_viewer_app(site.ctx, ohif))
    assert client.get("/app.bundle.js").headers["content-type"].startswith("application/javascript")
    assert client.get("/viewer/dicomjson").text == "<html>OHIF</html>"  # app routes get index.html
    assert client.get("/..%2f..%2fsettings.toml").text == "<html>OHIF</html>"  # never outside vendor/ohif
    config = client.get("/app-config.js").text
    assert config == CONFIG_JS.read_text(encoding="utf-8")
    assert "dicomjson" in config and "http" not in config.lower()  # no remote data source of any kind
    assert "dicomweb'" not in config and "configUrl" not in config  # dicomlocal: /local page only (D-072)


def test_viewer_not_installed_and_roles(site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(viewer, "OHIF_DIR", tmp_path / "missing")
    rid, _ = _record(site)
    r = site.clients["reviewer"].post(f"/api/pending/{rid}/viewer")
    assert r.status_code == 409 and r.json()["error"] == "viewer_not_installed"
    assert site.clients["auditor"].post(f"/api/pending/{rid}/viewer").status_code == 403
    assert site.clients["reviewer"].post("/api/pending/S000000000000/viewer").status_code in (404, 409)
