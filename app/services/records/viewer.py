"""Open a pending image in the station's own DICOM viewer (owner, D-070). TR-REV-05.

The reviewer may check a de-identified pending image in the program the operating system uses for ``.dcm``
files (for example RadiAnt on Windows, OsiriX or Horos on macOS). Only the de-identified copy in
``work/pending`` is opened, on this computer; nothing is sent anywhere. The station cannot see what the
reviewer did in that program, so this does not count as the full-size view the A7-I check needs (that is the
in-app viewer). Every opening is audited with the record and image ID only.
"""

from __future__ import annotations

import logging
import os
import subprocess  # noqa: S404 - fixed argv to the OS file opener, no shell
import sys
from collections.abc import Callable
from pathlib import Path

from app.auth.errors import Actor, AppError
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.records.pending import image_path
from app.store import audit

log = logging.getLogger(__name__)


def _os_open(path: Path) -> None:
    """Hand the file to the operating system's default program for its type."""
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - local file, default program (mypy checks this branch on Windows only)
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.run([opener, str(path)], check=True, timeout=30)  # noqa: S603 - fixed argv, no shell


LAUNCH: Callable[[Path], None] = _os_open  # tests replace this


def open_in_viewer(ctx: ServiceContext, actor: Actor, record_id: str, image_id: str) -> dict[str, str]:
    access.check(ctx, actor, "pending.view", "pending.image")
    path, version = image_path(ctx, record_id, image_id)
    try:
        LAUNCH(path)
    except (OSError, subprocess.SubprocessError):
        log.warning("viewer launch failed record_id=%s", record_id)
        raise AppError(
            409, "no_viewer", "No program is set to open .dcm files on this computer. Install a DICOM viewer."
        ) from None
    with ctx.db.transaction() as s:
        audit.append_event(
            s, "record.image_opened_external", "record", record_id,
            {"version": version, "image_id": image_id}, actor.user_id,
        )  # fmt: skip
    return {"status": "opened"}
