"""Filter choices for the Records screen (SPEC §5.4) and one finalised image as PNG. TR-REV-01 (records side).

The choices are the values present on finalised records (withdrawn included, so the withdrawn filter keeps
working): modalities, body parts, finding categories with their labels, and the reviewers who decided them
as ``{user_id, username}``. Usernames are staff logins, never patient data. The image PNG is rendered from
the de-identified file in ``output/records/<rid>``; a withdrawn record has none.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.auth.errors import Actor, not_found
from app.deid.record.preview import render_png
from app.deid.schemas import load_finding_categories
from app.services.auth import access
from app.services.context import ServiceContext
from app.store.repos import records as recs
from app.store.repos import users

IMAGE_ID = re.compile(r"^S[0-9A-F]{12}-\d{4}-\d{6}(-[a-z])?$")
FULL_SIZE = 1 << 16  # larger than any image side: the renderer never shrinks it


def _labels() -> dict[str, str]:
    return {str(c["code"]): str(c["label"]) for c in load_finding_categories()["categories"]}


def record_filters(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    access.check(ctx, actor, "records.view", "records.filters")
    modalities: set[str] = set()
    body_parts: set[str] = set()
    categories: set[str] = set()
    reviewer_ids: set[str] = set()
    with ctx.db.session() as s:
        for record in recs.finalised_records(s):
            ver = recs.get_version(s, record.record_id, record.finalised_version or 0)
            if ver is None:
                continue
            row = json.loads(ver.row_json)
            modalities.update(row.get("modalities") or [])
            if row.get("body_part"):
                body_parts.add(row["body_part"])
            if row.get("finding_category"):
                categories.add(row["finding_category"])
            if (row.get("qa") or {}).get("reviewer_id"):
                reviewer_ids.add(row["qa"]["reviewer_id"])
        reviewers = []
        for uid in sorted(reviewer_ids):
            user = users.get_user(s, uid)
            reviewers.append({"user_id": uid, "username": user.username if user else uid})
    labels = _labels()
    return {
        "modalities": sorted(modalities),
        "body_parts": sorted(body_parts),
        "finding_categories": [{"code": c, "label": labels.get(c, c)} for c in sorted(categories)],
        "reviewers": sorted(reviewers, key=lambda r: r["username"]),
    }


def finalised_images(ctx: ServiceContext, record_id: str) -> tuple[int, list[str]]:
    """(finalised version, its image IDs in order); (0, []) for a withdrawn or never finalised record."""
    with ctx.db.session() as s:
        record = recs.get_record(s, record_id)
        if record is None or record.state == "withdrawn" or not record.finalised_version:
            return 0, []
        ver = recs.get_version(s, record_id, record.finalised_version)
        return record.finalised_version, list(json.loads(ver.row_json).get("image_ids") or []) if ver else []


def finalised_image_path(ctx: ServiceContext, record_id: str, image_id: str) -> tuple[Path, int]:
    """The output DICOM file of one image of the finalised version, and that version."""
    if not IMAGE_ID.match(image_id or "") or not image_id.startswith(f"{record_id}-"):
        raise not_found("No such image.")
    version, ids = finalised_images(ctx, record_id)
    path = ctx.paths.records_dir / record_id / f"{image_id}.dcm"
    if image_id not in ids or not path.is_file():
        raise not_found("No such image.")
    return path, version


def image_png(ctx: ServiceContext, actor: Actor, record_id: str, image_id: str, full: bool = False) -> bytes:
    """One image of the latest finalised version (2048 px longest side, or ``full`` = native size)."""
    access.check(ctx, actor, "records.view", "records.image")
    path, _version = finalised_image_path(ctx, record_id, image_id)
    return render_png(path, FULL_SIZE if full else 2048)
