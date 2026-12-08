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
from app.services.records.facets import finalised_image_path, finalised_images
from app.services.records.pending import image_path, latest_pending_version, pending_image_ids
from app.store import audit

TOKEN_TTL = 30 * 60
EXPIRED = "This viewer link has expired. Open the viewer again from the record screen."
MAX_TOKENS = 200


@dataclass(frozen=True)
class Grant:
    record_id: str
    version: int
    expires: float
    # pending: de-identified pending files; finalised: the approved output files (D-073);
    # original: the OHIF local-file page only (D-072)
    kind: str = "pending"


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


FILE_KINDS = ("pending", "finalised")  # tokens that give the viewer a study and its .dcm files


def grant_for(token: str, kinds: tuple[str, ...] = FILE_KINDS) -> Grant:
    with _lock:
        grant = _grants.get(token)
    if grant is None or grant.expires <= time.monotonic() or grant.kind not in kinds:
        raise not_found(EXPIRED)
    return grant


def require_installed(ohif_dir: Path | None = None) -> None:
    if not viewer_installed(ohif_dir):
        raise AppError(409, "viewer_not_installed", "The DICOM viewer is not installed on this station.")


def open_viewer(
    ctx: ServiceContext, actor: Actor, record_id: str, ohif_dir: Path | None = None
) -> dict[str, str]:
    """A viewer URL for the latest pending version of the record (``pending.view``)."""
    access.check(ctx, actor, "pending.view", "pending.viewer")
    require_installed(ohif_dir)
    return _link(ctx, actor, record_id, latest_pending_version(ctx, record_id), "pending")


def open_finalised_viewer(
    ctx: ServiceContext, actor: Actor, record_id: str, ohif_dir: Path | None = None
) -> dict[str, str]:
    """A viewer URL for the approved output files of a finalised record (``records.view``, D-073)."""
    access.check(ctx, actor, "records.view", "records.viewer")
    require_installed(ohif_dir)
    version, ids = finalised_images(ctx, record_id)
    if not ids:
        raise not_found("No approved images for this record.")
    return _link(ctx, actor, record_id, version, "finalised")


def _link(ctx: ServiceContext, actor: Actor, record_id: str, version: int, kind: str) -> dict[str, str]:
    token = issue(record_id, version, kind)
    with ctx.db.transaction() as s:
        details = {"version": version, "files": kind}
        audit.append_event(s, "record.viewer_opened", "record", record_id, details, actor.user_id)
    origin = viewer_origin(ctx)
    study = quote(f"{origin}/data/{token}/study.json", safe="")
    return {"url": f"{origin}/viewer/dicomjson?url={study}"}


def manifest(ctx: ServiceContext, token: str) -> dict[str, Any]:
    """The OHIF ``dicomjson`` study description for the token's record (de-identified files only)."""
    grant = grant_for(token)
    if grant.kind == "finalised":
        version, ids = finalised_images(ctx, grant.record_id)
        if version != grant.version:
            raise not_found(EXPIRED)
    else:
        ids = pending_image_ids(ctx, grant.record_id, grant.version)
    images = [(i, _path(ctx, grant, i)) for i in ids]
    origin = viewer_origin(ctx)
    data = build_manifest(images, lambda image_id: f"{origin}/data/{token}/{image_id}.dcm")
    json.dumps(data)  # fails here, not in the browser, if a value is not JSON
    return data


def _path(ctx: ServiceContext, grant: Grant, image_id: str) -> Path:
    find = finalised_image_path if grant.kind == "finalised" else image_path
    path, version = find(ctx, grant.record_id, image_id)
    if version != grant.version:
        raise not_found(EXPIRED)
    return path


def dicom_path(ctx: ServiceContext, token: str, image_id: str) -> Path:
    return _path(ctx, grant_for(token), image_id)


def reset() -> None:
    """Forget every token (tests)."""
    with _lock:
        _grants.clear()
