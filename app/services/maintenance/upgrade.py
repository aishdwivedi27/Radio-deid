"""Database migrations as an audited step (SPEC §15.3 step 6, §15.6). TR-INST-04.

``python -m app migrate`` (run by the installer in update mode) and every ``serve`` start call
``upgrade_db``: it brings ``app.db`` to the newest migration shipped with this release and, when the
revision changed on an existing database, writes ``app.upgraded`` to the audit log with the revisions and
the app version only. A new, empty database (first start) is created without an event.

Before a pending migration runs on an existing database, a consistent copy (SQLite online backup) and the
audit head anchor go to ``app_data/pre_upgrade_<time>/``, inside app_data and so under its permissions: the
rollback point if a migration fails (installer update mode puts the old app back; INSTALL_GUIDE Part F).
"""

from __future__ import annotations

import datetime as dt
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.deid.version import APP_VERSION
from app.store import audit, audit_anchor
from app.store.db import Database, current_revision, head_revision, init_db


@dataclass(frozen=True)
class Upgrade:
    before: str | None
    after: str | None
    snapshot: Path | None = None

    @property
    def changed(self) -> bool:
        return self.before != self.after

    def message(self) -> str:
        if self.before is None:
            return f"database created at {self.after}"
        if not self.changed:
            return f"database already at {self.after}; nothing to do"
        return f"database upgraded from {self.before} to {self.after} (copy taken first: {self.snapshot})"


def snapshot_db(db_path: Path) -> Path:
    folder = db_path.parent / f"pre_upgrade_{dt.datetime.now():%Y%m%d-%H%M%S}"
    folder.mkdir()
    src, dst = sqlite3.connect(db_path), sqlite3.connect(folder / db_path.name)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    anchor = db_path.parent / audit_anchor.FILE_NAME
    if anchor.is_file():
        shutil.copy2(anchor, folder / anchor.name)
    return folder


def upgrade_db(settings: Settings) -> Upgrade:
    path = settings.db_path
    before: str | None = None
    if path.is_file():
        probe = Database(path)
        try:
            before = current_revision(probe)
        finally:
            probe.dispose()
    snapshot = snapshot_db(path) if before is not None and before != head_revision() else None
    db = init_db(path)
    try:
        after = current_revision(db)
        result = Upgrade(before, after, snapshot)
        if before is not None and result.changed:
            with db.transaction() as s:
                details = {"from": before, "to": after, "app_version": APP_VERSION}
                audit.append_event(s, "app.upgraded", "database", str(after), details)
    finally:
        db.dispose()
    return result
