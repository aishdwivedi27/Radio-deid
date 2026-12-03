"""``restore --key-only``: put the key back from a key backup (ADMIN_GUIDE §6; D-062). TR-INST-03, TR-SEC-03.

For a station whose key is gone but whose full backups are lost too (a full backup already holds the key).
Command line only, app stopped. Rules:

- the file must be a key backup (a full backup is restored with ``restore`` alone);
- refused when the station already has a key: nothing is ever overwritten;
- when first-run setup is complete, a Custodian of **this** station signs in (user name and password), and
  every finalised record must carry the backup's key fingerprint, so a wrong key cannot be put back;
- on a fresh install (no setup yet) the passphrase is enough; first-run setup then adopts the key
  (``setup.completed`` with ``key_existed``) instead of making a new one.

Audited ``key.restored`` (fingerprint only) when the station has a database.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.auth import passwords as pw
from app.auth.errors import AppError, conflict
from app.auth.permissions import CUSTODIAN
from app.deid.keys import key_fingerprint
from app.services.auth.setup import is_complete
from app.store import audit
from app.store import backup as bk
from app.store.db import Database, init_db
from app.store.models.records import RecordVersion
from app.store.repos import users as repo


@dataclass(frozen=True)
class KeyRestored:
    key_fingerprint: str
    audited: bool


def needs_custodian(app_data_dir: Path) -> bool:
    """True when first-run setup is complete, so a Custodian of this station must sign in."""
    db_file = app_data_dir / bk.DB_NAME
    if not db_file.is_file():
        return False
    db = Database(db_file)
    try:
        with db.session() as s:
            return is_complete(s)
    except OperationalError:
        return False  # an empty database file: nothing set up yet
    finally:
        db.dispose()


def _check_custodian(db: Database, username: str, password: str) -> str:
    with db.session() as s:
        user = repo.by_username(s, username)
        if user is None or user.disabled or not pw.verify_password(user.pw_hash, password):
            raise AppError(403, "restore_denied", "User name or password is not correct on this station.")
        if CUSTODIAN not in repo.roles_of(s, user.id):
            raise AppError(403, "restore_denied", "Only the Custodian may restore the key.")
        return user.id


def _record_fingerprints(db: Database) -> set[str]:
    with db.session() as s:
        rows = s.scalars(select(RecordVersion.row_json).where(RecordVersion.state == "finalised")).all()
    return {str(json.loads(r).get("key_fingerprint", "")) for r in rows}


def _write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def restore_key(
    app_data_dir: Path, blob: bytes, passphrase: str, username: str | None = None, password: str | None = None
) -> KeyRestored:
    contents = bk.open_backup(blob, passphrase)
    if contents.manifest.get("kind") != "key" or bk.KEY_NAME not in contents.members:
        raise AppError(422, "not_key_backup", "This is a full backup: run restore without --key-only.")
    raw = contents.members[bk.KEY_NAME]
    fp = key_fingerprint(bytes.fromhex(raw.decode("ascii").strip()))
    key_path = app_data_dir / bk.KEY_NAME
    if key_path.exists():
        raise conflict("This station already has a key. Nothing was changed.", "key_exists")
    user_id: str | None = None
    db_file = app_data_dir / bk.DB_NAME
    if needs_custodian(app_data_dir):
        db = Database(db_file)
        try:
            user_id = _check_custodian(db, username or "", password or "")
            made_with = _record_fingerprints(db) - {""}
        finally:
            db.dispose()
        if made_with and made_with != {fp}:
            raise conflict(
                f"The records on this station were made with another key ({', '.join(sorted(made_with))}); "
                f"this backup holds key {fp}. Nothing was changed.",
                "key_mismatch",
            )
    app_data_dir.mkdir(parents=True, exist_ok=True)
    _write_private(key_path, raw)
    if not db_file.is_file():
        return KeyRestored(fp, audited=False)
    db = init_db(db_file)
    try:
        with db.transaction() as s:
            audit.append_event(s, "key.restored", "key", fp, {"key_fingerprint": fp}, user_id)
    finally:
        db.dispose()
    return KeyRestored(fp, audited=True)
