"""Release build (SPEC §15.1) and installer scripts (§15.3).

No network: wheel downloads are exercised by the release build itself and the macOS CI install smoke test;
the full Windows install is run by hand (T22)."""

from __future__ import annotations

import argparse
import hashlib
import zipfile
from pathlib import Path

import pytest

from tools import build_release, make_refusal_test, release_lock

REPO = Path(__file__).resolve().parents[2]
INSTALL = REPO / "install"


def test_lock_parse_and_platform_markers() -> None:
    entries = release_lock.parse(REPO / "requirements.lock")
    names = {e.name for e in entries}
    assert {"pydicom", "fastapi", "rapidocr-onnxruntime", "en-core-web-sm"} <= names
    assert all(e.hashes for e in entries)
    win = {e.name for e in release_lock.for_platform(entries, "win_amd64")}
    mac = {e.name for e in release_lock.for_platform(entries, "macosx_arm64")}
    win_only = {"colorama", "pyreadline3"}  # sys_platform == 'win32' only
    assert win_only <= win and not win_only & mac
    assert win - win_only == mac


def test_offline_lock_pins_urls_and_keeps_hashes(tmp_path: Path) -> None:
    entries = release_lock.parse(REPO / "requirements.lock")
    text = release_lock.offline_lock(entries, tmp_path / "requirements.lock").read_text(encoding="utf-8")
    assert "https://" not in text and "en-core-web-sm==3.8.0" in text
    assert text.count("--hash=sha256:") == sum(len(e.hashes) for e in entries)
    again = release_lock.parse(tmp_path / "requirements.lock")  # the shipped lock parses the same way
    assert [(e.name, e.hashes) for e in again] == [(e.name, e.hashes) for e in entries]


def test_package_contents_checksums_and_zip(tmp_path: Path) -> None:  # TR-INST-01
    stage = tmp_path / "stage"
    stage.mkdir()
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html>")
    build_release.copy_source(stage, dist, allow_missing_guides=True, log=lambda _m: None)
    build_release.make_reference(stage, log=lambda _m: None)
    needed = ("app/__main__.py", "docs/schemas/dicom_allowlist.json", "install/install.ps1",
              "install/install.sh", "start.ps1", "stop.ps1", "start.command", "stop.command",
              "web/dist/index.html", "reference/sample_inbox/.sample_inbox_marker",
              "reference/refusal_test/REFUSAL_TEST.dcm")  # fmt: skip
    for name in needed:
        assert (stage / name).is_file(), name
    files = [p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()]
    assert not [
        f
        for f in files
        if f.startswith("tests/") or "__pycache__" in f or f.endswith((".key", "app.db")) or "app_data" in f
    ]
    assert not [f for f in files if f.split("/")[-1] in ("settings.toml", "CLAUDE.md", "SPEC.md")]
    sums = build_release.write_checksums(stage).read_text(encoding="utf-8").splitlines()
    assert len(sums) == len(files)
    digest, rel = sums[0].split("  ", 1)
    assert hashlib.sha256((stage / rel).read_bytes()).hexdigest() == digest
    target = build_release.make_zip(stage, tmp_path / "DeidStation-test.zip")
    with zipfile.ZipFile(target) as zf:
        names = zf.namelist()
    assert "install/install.ps1" in names and "CHECKSUMS.txt" in names  # unzips straight into app/


def test_refusal_file_in_package_is_the_pinned_one(tmp_path: Path) -> None:
    target = make_refusal_test.main(tmp_path)
    assert build_release.sha256(target) == make_refusal_test.SHA256


def test_unknown_platform_is_refused() -> None:
    args = argparse.Namespace(platforms=["solaris"], out=Path("unused"), cache=None)
    with pytest.raises(SystemExit, match="unknown platform"):
        build_release.build(args)


def test_intel_mac_is_not_a_platform(monkeypatch: pytest.MonkeyPatch) -> None:  # TR-PLAT-01, D-063
    assert "macosx_x86_64" not in release_lock.PLATFORMS
    monkeypatch.setattr(build_release.sys, "platform", "darwin")
    monkeypatch.setattr(build_release.platform, "machine", lambda: "x86_64")
    with pytest.raises(SystemExit, match="Intel Macs are not a supported platform"):
        build_release.current_platform()
    monkeypatch.setattr(build_release.platform, "machine", lambda: "arm64")
    assert build_release.current_platform() == "macosx_arm64"
    sh = (INSTALL / "install.sh").read_text(encoding="ascii")
    assert "hw.optional.arm64" in sh and "macosx_x86_64" not in sh  # Rosetta-safe Apple silicon check


@pytest.mark.parametrize("name", ["install.ps1", "start.ps1", "stop.ps1"])
def test_powershell_scripts_are_ascii(name: str) -> None:
    (INSTALL / name).read_bytes().decode("ascii")  # Windows PowerShell 5.1 reads non-BOM files as ANSI


@pytest.mark.parametrize("name", ["install.sh", "start.command", "stop.command"])
def test_shell_scripts_have_unix_line_endings(name: str) -> None:
    data = (INSTALL / name).read_bytes()
    assert b"\r\n" not in data and data.startswith(b"#!/bin/bash\n")


def test_installers_follow_the_contract() -> None:  # TR-INST-02, TR-INST-04, TR-PLAT-01
    ps1 = (INSTALL / "install.ps1").read_text(encoding="ascii")
    sh = (INSTALL / "install.sh").read_text(encoding="ascii")
    for text in (ps1, sh):
        assert "--no-index" in text and "--require-hashes" in text  # offline, hash-checked (§15.3 step 2)
        for folder in ("inbox", "output", "app_data", "backups", "logs"):  # step 4
            assert folder in text
        assert "doctor" in text and "migrate" in text and "app-old" in text  # steps 5, 6
        assert "never deleted" in text  # uninstall keeps data_root (§15.6)
    assert "icacls" in ps1 and "chmod 700" in sh
    assert "*S-1-5-32-544" in ps1 and "*S-1-5-18" in ps1  # Administrators, SYSTEM by SID
    data_root_removed = [ln for ln in (ps1 + sh).splitlines() if "Remove-Item" in ln or "rm -rf" in ln]
    assert not [ln for ln in data_root_removed if "root" in ln.lower() and "data" in ln.lower()]
