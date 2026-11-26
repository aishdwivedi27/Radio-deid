"""Release package files (SPEC §13.4). TR-REL-01, TR-REL-03.

The package is built in ``app_data/work/release_tmp/<release_id>/`` and only a complete, fsynced folder is
moved to ``output/releases/<release_id>/`` (copied to ``.new-<id>`` first if the two are on different
volumes, then renamed), so a crash never leaves a half-written package under ``output``. ``discard``
removes a temporary build (reconcile, after a crash).
"""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

from app.store.output.jsonl import fsync_dir


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def copy_tree(src: Path, dst: Path) -> list[Path]:
    """Copy the files of ``src`` (one level of record folder content) into ``dst``; returns the copies."""
    dst.mkdir(parents=True, exist_ok=True)
    out = []
    for f in sorted(src.iterdir()):
        if f.is_file():
            target = dst / f.name
            shutil.copyfile(f, target)
            out.append(target)
    return out


def write_zip(root: Path, members: list[str], zip_path: Path) -> None:
    """Zip ``members`` (paths relative to ``root``, in the given order) and fsync the archive."""
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in members:
            zf.write(root / name, arcname=name)
    with zip_path.open("rb+") as fh:
        os.fsync(fh.fileno())


def install(tmp_dir: Path, target: Path) -> None:
    """Move the finished ``tmp_dir`` to ``target`` (which must not exist yet)."""
    if target.exists():
        raise FileExistsError(f"{target.name}: release folder exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        tmp_dir.rename(target)
    except OSError:  # app_data and output on different volumes
        staging = target.parent / f".new-{target.name}"
        if staging.exists():
            shutil.rmtree(staging)
        shutil.copytree(tmp_dir, staging)
        staging.rename(target)
        shutil.rmtree(tmp_dir)
    fsync_dir(target.parent)


def discard(path: Path) -> bool:
    if path.exists():
        shutil.rmtree(path)
        return True
    return False
