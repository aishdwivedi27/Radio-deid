"""Downloads of the append-only output files (SPEC §5.1, §5.2). TR-REL-NF-01, TR-WDR-03.

``records|images|withdrawals`` × ``csv|jsonl`` stream the file bytes as written, up to the end of the last
**acknowledged** append (the largest ``append_log`` end offset; for CSV at least the header). Bytes after it
are an append still in progress or a crash fragment that reconcile will repair, so they are never served.
``.json`` is a JSON array built from the JSONL lines (``query.export_json_array``).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from app.auth.errors import Actor, not_found
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.records.query import export_json_array
from app.store.repos import append_log

KINDS = ("records", "images", "withdrawals")
MEDIA = {"csv": "text/csv; charset=utf-8", "jsonl": "application/x-ndjson", "json": "application/json"}
CHUNK = 1 << 16


@dataclass(frozen=True)
class Download:
    filename: str
    media_type: str
    body: Iterator[bytes]


def acknowledged_size(ctx: ServiceContext, path: Path) -> int:
    with ctx.db.session() as s:
        logged = append_log.max_offset(s, path.name)
    if path.suffix == ".csv" and path.exists():
        with path.open("rb") as fh:
            header = fh.readline()
        if header.endswith(b"\n"):
            logged = max(logged, len(header))
    return min(logged, path.stat().st_size) if path.exists() else 0


def _stream(path: Path, limit: int) -> Iterator[bytes]:
    if limit <= 0:
        return
    with path.open("rb") as fh:
        left = limit
        while left > 0:
            chunk = fh.read(min(CHUNK, left))
            if not chunk:
                return
            left -= len(chunk)
            yield chunk


def download(ctx: ServiceContext, actor: Actor, kind: str, fmt: str) -> Download:
    access.check(ctx, actor, "records.view", "records.download")
    if kind not in KINDS or fmt not in MEDIA:
        raise not_found("No such download.")
    name = f"{kind}.{fmt}"
    if fmt == "json":
        return Download(name, MEDIA[fmt], export_json_array(ctx, kind))
    path = ctx.paths.output_file(name)
    return Download(name, MEDIA[fmt], _stream(path, acknowledged_size(ctx, path)))
