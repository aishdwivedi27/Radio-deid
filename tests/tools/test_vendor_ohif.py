"""Vendoring the OHIF build and shipping it in the release (owner, D-071). TR-REV-05, TR-SEC-01.

The vendored copy has no service worker (it fetched workbox from a Google CDN) and no Google Healthcare
demo files; its config is a stub replaced at runtime; the release refuses a vendor folder that no longer
matches its manifest, and builds without it only when told to (CI).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import build_release, vendor_ohif

INDEX = (
    '<html><head><script rel="preload" as="script" src="/app-config.js"></script>'
    '<script rel="preload" as="script" type="module" src="/init-service-worker.js"></script>'
    '<script defer src="/app.bundle.js"></script></head></html>'
)


def _source(tmp_path: Path) -> Path:
    src = tmp_path / "build"
    (src / "assets").mkdir(parents=True)
    (src / "index.html").write_text(INDEX, encoding="utf-8")
    (src / "OHIF_LICENSE.txt").write_text("MIT", encoding="utf-8")
    (src / "app-config.js").write_text("wadoRoot: 'https://d14fa38qiwhyfd.cloudfront.net/dicomweb'", "utf-8")
    for name in ("sw.js", "init-service-worker.js", "google.js", "app.bundle.js", "assets/x.png"):
        (src / name).write_text("x", encoding="utf-8")
    return src


def test_vendor_strips_network_parts(tmp_path: Path) -> None:
    target = tmp_path / "vendor" / "ohif"
    assert vendor_ohif.vendor(_source(tmp_path), target) == 5  # index, licence, config stub, bundle, asset
    assert not any((target / n).exists() for n in ("sw.js", "init-service-worker.js", "google.js"))
    html = (target / "index.html").read_text(encoding="utf-8")
    assert "init-service-worker" not in html and "/app.bundle.js" in html
    assert "cloudfront" not in (target / "app-config.js").read_text(encoding="utf-8")
    names = [line.split("  ", 1)[1] for line in (target / "MANIFEST.sha256").read_text("utf-8").splitlines()]
    assert names == sorted(names) and "assets/x.png" in names and "MANIFEST.sha256" not in names


def test_vendor_refuses_a_folder_that_is_not_ohif(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="not an OHIF build"):
        vendor_ohif.vendor(tmp_path, tmp_path / "out")


def test_release_copies_checked_viewer(tmp_path: Path) -> None:
    source = tmp_path / "vendor" / "ohif"
    vendor_ohif.vendor(_source(tmp_path), source)
    stage, log = tmp_path / "stage", []
    build_release.copy_viewer(stage, allow_missing=False, log=log.append, source=source)
    assert (stage / "vendor" / "ohif" / "index.html").is_file() and "manifest checked" in log[-1]
    (source / "app.bundle.js").write_text("tampered", encoding="utf-8")
    with pytest.raises(SystemExit, match="does not match MANIFEST"):
        build_release.copy_viewer(tmp_path / "stage2", allow_missing=False, log=log.append, source=source)


def test_release_without_viewer_only_when_allowed(tmp_path: Path) -> None:
    missing, log = tmp_path / "none", []
    with pytest.raises(SystemExit, match="vendor/ohif missing"):
        build_release.copy_viewer(tmp_path / "s", allow_missing=False, log=log.append, source=missing)
    build_release.copy_viewer(tmp_path / "s", allow_missing=True, log=log.append, source=missing)
    assert "without the DICOM viewer" in log[-1] and not (tmp_path / "s").exists()
