"""Encrypted backups as browser downloads (SPEC §15.4, §15.6; D-054). TR-INST-03. Custodian only.

``POST /api/backup`` (full: database, key, settings, audit anchor) and ``POST /api/key/backup`` (the key
only). Body: the Custodian's password typed again and a backup passphrase (12+ characters). The station
encrypts, opens the file again to verify it, audits, and sends it as ``application/octet-stream`` with
``X-Backup-SHA256``; the browser's save dialog chooses the USB drive. Restore is command line only.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel

from app.api.deps import Ctx, require
from app.auth.errors import Actor
from app.services.maintenance import backup

router = APIRouter(prefix="/api")
Custodian = Annotated[Actor, Depends(require("key.manage"))]


class BackupBody(BaseModel):
    password: str  # the signed-in Custodian's own password, typed again (CR-01)
    passphrase: str | None = None  # encrypts the file; kept in the centre's password register


def _download(made: backup.Made) -> Response:
    headers = {
        "Content-Disposition": f'attachment; filename="{made.filename}"',
        "X-Backup-SHA256": made.sha256,
    }
    return Response(made.blob, media_type="application/octet-stream", headers=headers)


@router.post("/backup")
def full_backup(body: BackupBody, ctx: Ctx, actor: Custodian) -> Response:
    return _download(backup.make_backup(ctx, actor, body.password, body.passphrase, "full"))


@router.post("/key/backup")
def key_backup(body: BackupBody, ctx: Ctx, actor: Custodian) -> Response:
    return _download(backup.make_backup(ctx, actor, body.password, body.passphrase, "key"))
