#!/usr/bin/env python3
"""Build ``DeidStation-<version>.zip`` (SPEC §15.1). Run on the consultant's computer, with the internet.

The zip unpacks straight into the station's ``app`` folder (INSTALL_GUIDE A9 / B10), so its root holds:
``app/`` (source), ``web/dist/``, ``docs/schemas/`` (read at runtime) and the IT guides, ``pyproject.toml``,
``requirements.lock`` (offline form, hashed), ``wheelhouse/<platform>/`` (every dependency as a binary
wheel, including the spaCy model; RapidOCR's ONNX models are inside its wheel), ``install/install.ps1`` and
``install/install.sh``, ``start.ps1`` / ``stop.ps1`` / ``start.command`` / ``stop.command``,
``reference/sample_inbox/`` (generated, synthetic), ``reference/refusal_test/`` (generated),
``settings.example.toml``, ``VERSION`` and ``CHECKSUMS.txt`` (SHA-256 of every other file).

A wheel missing for a platform fails the build (D-012); nothing is built from source on the station.
The zip's own SHA-256 is printed and written next to it, to send to the centre separately (guide A8).

Usage (PowerShell and zsh alike):
  python tools/build_release.py                         # all three platforms, into build/
  python tools/build_release.py --platforms current     # this computer's platform only (CI smoke test)
  python tools/build_release.py --platforms win_amd64 --out build --cache build/wheel-cache
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import platform
import shutil
import subprocess  # nosec B404 - fixed commands, no shell
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.deid.version import APP_VERSION  # noqa: E402
from tools import make_refusal_test, release_lock  # noqa: E402

GUIDES = ("INSTALL_GUIDE.md", "INSTALL_GUIDE.docx", "ADMIN_GUIDE.md", "SOP_REVIEW.md", "INCIDENT_RUNBOOK.md",
          "DATA_DICTIONARY.md")  # fmt: skip
REQUIRED_GUIDES = ("INSTALL_GUIDE.md",)
LAUNCHERS = ("start.ps1", "stop.ps1", "start.command", "stop.command")
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".mypy_cache", ".pytest_cache")
Log = Callable[[str], None]


def current_platform() -> str:
    machine = platform.machine().lower()
    if sys.platform == "win32":
        return "win_amd64"
    if sys.platform == "darwin":
        if machine not in ("arm64", "aarch64"):
            raise SystemExit(
                "Intel Macs are not a supported platform (D-063); use Apple silicon or --platforms"
            )
        return "macosx_arm64"
    return "linux_x86_64"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _run(cmd: list[str], cwd: Path = REPO) -> None:
    done = subprocess.run(cmd, cwd=cwd, check=False)  # noqa: S603  # nosec B603 - fixed arguments
    if done.returncode != 0:
        raise SystemExit(f"build failed: {' '.join(cmd[:4])} ... exited {done.returncode}")


def build_web(log: Log) -> Path:
    npm = shutil.which("npm") or "npm"
    log("web: npm run build")
    _run([npm, "--prefix", "web", "run", "build"])
    dist = REPO / "web" / "dist"
    if not (dist / "index.html").is_file():
        raise SystemExit("build failed: web/dist/index.html missing")
    return dist


def copy_source(stage: Path, web_dist: Path, allow_missing_guides: bool, log: Log) -> None:
    shutil.copytree(REPO / "app", stage / "app", ignore=IGNORE)
    shutil.copytree(web_dist, stage / "web" / "dist")
    shutil.copytree(REPO / "docs" / "schemas", stage / "docs" / "schemas", ignore=IGNORE)
    shutil.copytree(REPO / "install", stage / "install", ignore=IGNORE)
    for name in GUIDES:
        src = REPO / "docs" / name
        if src.is_file():
            shutil.copy2(src, stage / "docs" / name)
        elif name in REQUIRED_GUIDES and not allow_missing_guides:
            raise SystemExit(f"build failed: docs/{name} missing (the IT guide ships with every release)")
    for name in (*LAUNCHERS, "pyproject.toml", "settings.example.toml"):
        src = REPO / ("install" if name in LAUNCHERS else "") / name
        shutil.copy2(src, stage / name)
    log("source, web/dist, docs/schemas, guides, installers and launchers copied")


def make_reference(stage: Path, log: Log) -> None:
    script = REPO / "tests" / "fixtures" / "make_sample_data.py"
    spec = importlib.util.spec_from_file_location("make_sample_data", script)
    if spec is None or spec.loader is None:
        raise SystemExit("build failed: tests/fixtures/make_sample_data.py not found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main(str(stage / "reference" / "sample_inbox"))
    target = make_refusal_test.main(stage / "reference" / "refusal_test")
    if sha256(target) != make_refusal_test.SHA256:
        raise SystemExit("build failed: refusal test file differs from the pinned SHA-256")
    log("reference/sample_inbox (synthetic) and reference/refusal_test generated")


def wheelhouse(stage: Path, entries: list[release_lock.Entry], plat: str, cache: Path, log: Log) -> int:
    """Download every wheel the platform needs (hash-checked) into a cache, then copy into the package."""
    wanted = release_lock.for_platform(entries, plat)
    folder = cache / plat
    folder.mkdir(parents=True, exist_ok=True)
    req = release_lock.write(wanted, cache / f"requirements-{plat}.txt", False, f"download list for {plat}")
    log(f"wheelhouse {plat}: {len(wanted)} packages")
    _run([sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
          "--platform", release_lock.PLATFORMS[plat]["tag"], "--python-version", "3.12",
          "--implementation", "cp", "--require-hashes", "-r", str(req), "-d", str(folder)])  # fmt: skip
    wheels = sorted(folder.glob("*.whl"))
    if len(wheels) < len(wanted):
        raise SystemExit(f"build failed: {plat} has {len(wheels)} wheels for {len(wanted)} packages")
    out = stage / "wheelhouse" / plat
    out.mkdir(parents=True)
    for whl in wheels:
        shutil.copy2(whl, out / whl.name)
    return len(wheels)


def copy_viewer(stage: Path, allow_missing: bool, log: Log, source: Path = REPO / "vendor" / "ohif") -> None:
    """The vendored OHIF build (D-071): checked against its MANIFEST.sha256, then copied to vendor/ohif."""
    manifest = source / "MANIFEST.sha256"
    if not manifest.is_file():
        if allow_missing:
            log("viewer: vendor/ohif missing, release built without the DICOM viewer")
            return
        raise SystemExit("build failed: vendor/ohif missing (run tools/vendor_ohif.py --from <OHIF build>)")
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if sha256(source / name) != digest:
            raise SystemExit(f"build failed: vendor/ohif/{name} does not match MANIFEST.sha256")
    shutil.copytree(source, stage / "vendor" / "ohif")
    log("viewer: vendor/ohif copied (manifest checked)")


def write_checksums(stage: Path) -> Path:
    lines = [
        f"{sha256(p)}  {p.relative_to(stage).as_posix()}"
        for p in sorted(stage.rglob("*"))
        if p.is_file() and p.name != "CHECKSUMS.txt"
    ]
    path = stage / "CHECKSUMS.txt"
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


def make_zip(stage: Path, target: Path) -> Path:
    target.unlink(missing_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                kind = zipfile.ZIP_STORED if p.suffix == ".whl" else zipfile.ZIP_DEFLATED
                zf.write(p, p.relative_to(stage).as_posix(), compress_type=kind)
    return target


def build(args: argparse.Namespace, log: Log = print) -> Path:
    platforms = [current_platform() if p == "current" else p for p in args.platforms]
    unknown = [p for p in platforms if p not in release_lock.PLATFORMS]
    if unknown:
        raise SystemExit(f"unknown platform(s): {unknown}; choose from {sorted(release_lock.PLATFORMS)}")
    out, cache = args.out.resolve(), (args.cache or args.out / "wheel-cache").resolve()
    stage = out / f"DeidStation-{APP_VERSION}"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    web_dist = REPO / "web" / "dist" if args.skip_web_build else build_web(log)
    copy_source(stage, web_dist, args.allow_missing_guides, log)
    make_reference(stage, log)
    copy_viewer(stage, args.allow_missing_viewer, log)
    entries = release_lock.parse(REPO / "requirements.lock")
    release_lock.offline_lock(entries, stage / "requirements.lock")
    for plat in platforms:
        log(f"wheelhouse {plat}: {wheelhouse(stage, entries, plat, cache, log)} wheels")
    (stage / "VERSION").write_bytes(f"{APP_VERSION}\n".encode("ascii"))
    write_checksums(stage)
    target = make_zip(stage, out / f"DeidStation-{APP_VERSION}.zip")
    digest = sha256(target)
    target.with_name(target.name + ".sha256").write_bytes(f"{digest}  {target.name}\n".encode("ascii"))
    log(f"built {target.name} ({target.stat().st_size / 1e6:.0f} MB), SHA-256 {digest}")
    return target


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("--platforms", nargs="+", default=["win_amd64", "macosx_arm64"])
    p.add_argument("--out", type=Path, default=REPO / "build")
    p.add_argument("--cache", type=Path, help="wheel download cache (default <out>/wheel-cache)")
    p.add_argument("--skip-web-build", action="store_true", help="use the existing web/dist")
    p.add_argument("--allow-missing-guides", action="store_true", help="CI: docs/ guides are git-ignored")
    p.add_argument("--allow-missing-viewer", action="store_true", help="CI: vendor/ohif is git-ignored")
    return p.parse_args(argv)


if __name__ == "__main__":
    build(parse())
