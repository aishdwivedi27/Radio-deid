"""Local OHIF DICOM viewer for a pending record (owner, D-071; replaces the D-070 OS program button).
TR-REV-05.

A reviewer asks for a viewer link (``open_viewer``): the station issues a random token, valid for
``TOKEN_TTL`` seconds and bound to one record version, and audits the opening (IDs only). The viewer server
on ``127.0.0.1:<viewer_port>`` serves OHIF and, for a valid token only, that record's study description and
its de-identified pending files (``manifest``, ``dicom_path``). Everything stays on this computer; tokens
live in memory, so a restart ends every open viewer. Viewing in OHIF does not count as the A7-I full-size
view (the in-app viewer records that).
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.auth.errors import Actor, AppError, not_found
from app.config import DEFAULT_VIEWER_PORT, LOOPBACK, OHIF_DIR
from app.deid.review.ohif_manifest import build_manifest
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.records.pending import image_path, latest_pending_version, pending_image_ids
from app.store import audit

TOKEN_TTL = 30 * 60
MAX_TOKENS = 200


@dataclass(frozen=True)
class Grant:
    record_id: str
    version: int
    expires: float
    kind: str = "pending"  # pending: the record's de-identified files; original: the /local page (D-072)


_grants: dict[str, Grant] = {}
_lock = threading.Lock()


def viewer_installed(ohif_dir: Path | None = None) -> bool:
    return ((ohif_dir or OHIF_DIR) / "index.html").is_file()


def viewer_port(ctx: ServiceContext) -> int:
    return ctx.settings.viewer_port if ctx.settings else DEFAULT_VIEWER_PORT


def viewer_origin(ctx: ServiceContext) -> str:
    return f"http://{LOOPBACK}:{viewer_port(ctx)}"


def issue(record_id: str, version: int, kind: str = "pending") -> str:
    now = time.monotonic()
    token = secrets.token_urlsafe(32)
    with _lock:
        for key in [k for k, g in _grants.items() if g.expires <= now]:
            del _grants[key]
        while len(_grants) >= MAX_TOKENS:
            del _grants[next(iter(_grants))]
        _grants[token] = Grant(record_id, version, now + TOKEN_TTL, kind)
    return token


def grant_for(token: str, kind: str = "pending") -> Grant:
    with _lock:
        grant = _grants.get(token)
    if grant is None or grant.expires <= time.monotonic() or grant.kind != kind:
        raise not_found("This viewer link has expired. Open the viewer again from the review screen.")
    return grant


def open_viewer(
    ctx: ServiceContext, actor: Actor, record_id: str, ohif_dir: Path | None = None
) -> dict[str, str]:
    """A viewer URL for the latest pending version of the record (``pending.view``)."""
    access.check(ctx, actor, "pending.view", "pending.viewer")
    if not viewer_installed(ohif_dir):
        raise AppError(409, "viewer_not_installed", "The DICOM viewer is not installed on this station.")
    version = latest_pending_version(ctx, record_id)
    token = issue(record_id, version)
    with ctx.db.transaction() as s:
        details = {"version": version}
        audit.append_event(s, "record.viewer_opened", "record", record_id, details, actor.user_id)
    origin = viewer_origin(ctx)
    study = quote(f"{origin}/data/{token}/study.json", safe="")
    return {"url": f"{origin}/viewer/dicomjson?url={study}"}


def manifest(ctx: ServiceContext, token: str) -> dict[str, Any]:
    """The OHIF ``dicomjson`` study description for the token's record (de-identified files only)."""
    grant = grant_for(token)
    ids = pending_image_ids(ctx, grant.record_id, grant.version)
    images = [(i, image_path(ctx, grant.record_id, i)[0]) for i in ids]
    origin = viewer_origin(ctx)
    data = build_manifest(images, lambda image_id: f"{origin}/data/{token}/{image_id}.dcm")
    json.dumps(data)  # fails here, not in the browser, if a value is not JSON
    return data


def dicom_path(ctx: ServiceContext, token: str, image_id: str) -> Path:
    grant = grant_for(token)
    path, version = image_path(ctx, grant.record_id, image_id)
    if version != grant.version:
        raise not_found("This viewer link has expired. Open the viewer again from the review screen.")
    return path


def reset() -> None:
    """Forget every token (tests)."""
    with _lock:
        _grants.clear()
