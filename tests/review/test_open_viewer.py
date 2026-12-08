"""Open a pending image in the station's DICOM viewer (owner, D-070). TR-REV-05.

Only the de-identified pending file is handed to the OS; the opening is audited with IDs only; it does not
count as the in-app full-size view; a missing viewer gives a clear 409; operators without pending.view and
unknown images are refused.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.services.records import viewer
from tests.deid.helpers import write_study
from tests.review.conftest import Site, audit_actions, pending_ids, start_job


def _record(site: Site) -> tuple[str, str]:
    folder = site.inbox / "dv"
    write_study(folder / "s", n=1, patient_id="DEMO-R-dv", accession="ACC-dv", name="Rao^Kiran")
    start_job(site, folder)
    [rid] = pending_ids(site)
    image_id = site.clients["reviewer"].get(f"/api/pending/{rid}").json()["images"][0]["image_id"]
    return rid, image_id


def test_opens_the_deidentified_pending_file(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(viewer, "LAUNCH", opened.append)
    rid, image_id = _record(site)
    rev = site.clients["reviewer"]
    r = rev.post(f"/api/pending/{rid}/image/{image_id}/open-viewer")
    assert r.status_code == 200 and r.json() == {"status": "opened"}
    assert opened == [site.ctx.paths.pending_root / rid / f"{image_id}.dcm"]
    assert "record.image_opened_external" in audit_actions(site)
    assert rev.get(f"/api/pending/{rid}").json()["viewed_full"] == []  # not the in-app full-size view


def test_no_viewer_installed_and_refusals(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(path: Path) -> None:
        raise OSError("no association")

    monkeypatch.setattr(viewer, "LAUNCH", fail)
    rid, image_id = _record(site)
    rev = site.clients["reviewer"]
    r = rev.post(f"/api/pending/{rid}/image/{image_id}/open-viewer")
    assert r.status_code == 409 and r.json()["error"] == "no_viewer"
    assert "record.image_opened_external" not in audit_actions(site)
    other = f"{rid}-0001-000999"
    assert rev.post(f"/api/pending/{rid}/image/{other}/open-viewer").status_code == 404
    assert site.clients["auditor"].post(f"/api/pending/{rid}/image/{image_id}/open-viewer").status_code == 403
