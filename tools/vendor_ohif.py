"""Fill ``vendor/ohif`` (git-ignored) from a prebuilt OHIF viewer folder (owner, D-071).

Copies the build, then makes it offline-only for the station: drops the service worker and the Google
Healthcare demo files, removes the service-worker script from ``index.html`` and replaces ``app-config.js``
with a stub (the viewer server serves ``app/api/ohif_app_config.js`` at that path). Writes
``vendor/ohif/MANIFEST.sha256`` so the release records exactly what shipped.

    python tools/vendor_ohif.py --from C:/path/to/ohif-local/viewer
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TARGET = REPO / "vendor" / "ohif"
DROP = ("sw.js", "init-service-worker.js", "google.js", "_headers", "_redirects", "serve.json")
SW_TAG = re.compile(r'<script[^>]*src="/init-service-worker\.js"[^>]*>\s*</script>')
STUB = "/* replaced at runtime by app/api/ohif_app_config.js (D-071) */\n"
REQUIRED = ("index.html", "OHIF_LICENSE.txt")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def vendor(source: Path, target: Path = TARGET) -> int:
    """Copy and strip; returns the number of files kept."""
    missing = [name for name in REQUIRED if not (source / name).is_file()]
    if missing:
        raise SystemExit(f"not an OHIF build: {missing} missing in {source}")
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(*DROP))
    index = target / "index.html"
    html = index.read_text(encoding="utf-8")
    index.write_text(SW_TAG.sub("", html), encoding="utf-8", newline="\n")
    (target / "app-config.js").write_text(STUB, encoding="utf-8", newline="\n")
    names = sorted(
        p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()
    )  # same on every OS
    lines = [f"{_sha(target / name)}  {name}" for name in names]
    (target / "MANIFEST.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return len(names)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--from", dest="source", type=Path, required=True, help="prebuilt OHIF viewer folder")
    args = p.parse_args(argv)
    print(f"vendor/ohif: {vendor(args.source.resolve())} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
