"""Release manifest (SPEC §13.4): built from plain facts and validated against
``docs/schemas/manifest.schema.json`` before anything is written. TR-REL-02.

Also the counts by modality and the ``sha256sum``-style checksum list used for ``MANIFEST.sha256``.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from app.deid.schemas import row_schema
from app.deid.types import DeidError


def validate(manifest: Mapping[str, Any]) -> None:
    errors = sorted(
        Draft202012Validator(row_schema("manifest")).iter_errors(dict(manifest)),
        key=lambda e: list(e.absolute_path),
    )
    if errors:
        where = ", ".join(f"/{'/'.join(map(str, e.absolute_path))} ({e.validator})" for e in errors[:5])
        raise DeidError(f"manifest fails its schema: {where}")


def counts(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    by_mod: dict[str, Counter[str]] = {}
    records = images = 0
    for row in rows:
        n = int(row.get("n_images") or 0)
        records, images = records + 1, images + n
        for m in row.get("modalities") or ["OT"]:
            c = by_mod.setdefault(str(m), Counter())
            c["records"] += 1
            c["images"] += n
    return {
        "records": records,
        "images": images,
        "by_modality": {m: dict(c) for m, c in sorted(by_mod.items())},
    }


def consent_counts(rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    c = Counter(str(r.get("consent_basis") or "waiver") for r in rows)
    return {"waiver": c.get("waiver", 0), "consent_flag": c.get("consent_flag", 0)}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def checksum_lines(root: Path, paths: Iterable[str]) -> bytes:
    """``<sha256>  <path>`` per file (forward slashes), the format ``sha256sum -c`` reads."""
    return "".join(f"{sha256_file(root / p)}  {p}\n" for p in sorted(paths)).encode("utf-8")
