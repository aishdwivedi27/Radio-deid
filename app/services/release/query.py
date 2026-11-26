"""Releases list, detail and download (SPEC §13.4). TR-REL-01, TR-REL-03.

Only a ``complete`` release can be downloaded; its zip is served from ``output/releases/<release_id>/``.
A failed or interrupted release shows its state and reason, never a package.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.auth.errors import Actor, not_found
from app.services.auth import access
from app.services.context import ServiceContext
from app.store.models.release import Release
from app.store.repos import releases as rel

RELEASE_ID = re.compile(r"^R[0-9A-F]{12}$")


def _item(r: Release) -> dict[str, Any]:
    return {
        "release_id": r.id,
        "export_type": r.export_type,
        "licensee_id": r.licensee_id,
        "channel": r.channel,
        "state": r.state,
        "record_count": r.record_count,
        "image_count": r.image_count,
        "zip_sha256": r.zip_sha256,
        "created_by": r.created_by,
        "created_at": r.created_at,
        "completed_at": r.completed_at,
        "failure": json.loads(r.failure_json) if r.failure_json else None,
    }


def list_releases(ctx: ServiceContext, actor: Actor) -> list[dict[str, Any]]:
    access.check(ctx, actor, "releases.create", "releases.list")
    with ctx.db.session() as s:
        return [_item(r) for r in rel.releases(s)]


def get_release(ctx: ServiceContext, actor: Actor, release_id: str) -> dict[str, Any]:
    access.check(ctx, actor, "releases.create", "releases.get")
    with ctx.db.session() as s:
        r = rel.get(s, release_id) if RELEASE_ID.match(release_id or "") else None
        if r is None:
            raise not_found("No such release.")
        out = _item(r)
        out["gate"] = json.loads(r.gate_report_json or "[]")
        out["manifest"] = json.loads(r.manifest_json) if r.state == "complete" else None
        out["cohort_filter"] = json.loads(r.filter_json or "{}")
        out["records"] = [{"record_id": rid, "version": v} for rid, v in rel.release_records(s, r.id)]
        return out


def zip_path(ctx: ServiceContext, actor: Actor, release_id: str) -> Path:
    access.check(ctx, actor, "releases.create", "releases.download")
    with ctx.db.session() as s:
        r = rel.get(s, release_id) if RELEASE_ID.match(release_id or "") else None
        complete = r is not None and r.state == "complete"
    path = ctx.paths.releases_dir / release_id / f"{release_id}.zip"
    if not complete or not path.is_file():
        raise not_found("No such complete release.")
    return path
