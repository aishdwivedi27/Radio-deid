"""Backup, key backup and restore (SPEC §7, §15.4, §15.6; D-054). TR-INST-03. Custodian only.

- ``make_backup``: kind ``full`` (database copy, key, settings, audit anchor) or ``key`` (the key only),
  encrypted with a passphrase the Custodian types (not their sign-in password). The file is opened again
  and every member compared before it is handed out ("Backup verified"). Audited ``export.created``
  (type ``backup``) or ``key.backed_up``, with the key fingerprint and member count only.
- ``restore``: command line only, with the app stopped. The Custodian's user name and password are checked
  against the database inside the backup. The current files move to ``app_data/pre_restore_<time>/``
  (nothing is deleted), the backup's files take their place, migrations run, and ``backup.restored`` is
  audited in the restored database.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.auth import passwords as pw
from app.auth import sessions as sess
from app.auth.errors import Actor, AppError, bad_request, forbidden
from app.auth.permissions import CUSTODIAN, has_permission
from app.deid.keys import key_fingerprint
from app.deid.version import APP_VERSION
from app.services.auth import access
from app.services.context import ServiceContext
from app.store import audit, audit_anchor
from app.store import backup as bk
from app.store.db import Database, init_db
from app.store.repos import users as repo

PERMISSION = "key.manage"


@dataclass(frozen=True)
class Made:
    blob: bytes
    filename: str
    sha256: str
    members: int
    key_fingerprint: str | None


def _fingerprint(key_path: Path) -> str | None:
    if not key_path.is_file():
        return None
    return key_fingerprint(bytes.fromhex(key_path.read_text(encoding="ascii").strip()))


def _members(ctx: ServiceContext, kind: str) -> dict[str, bytes]:
    key = ctx.paths.key_path
    if kind == "key":
        if not key.is_file():
            raise AppError(404, "no_key", "No key has been created yet.")
        return {bk.KEY_NAME: key.read_bytes()}
    db_bytes = bk.sqlite_snapshot(ctx.db.path)
    members = {bk.DB_NAME: db_bytes}
    head = bk.snapshot_head(db_bytes)
    if head is not None:
        members[bk.ANCHOR_NAME] = head
    if key.is_file():
        members[bk.KEY_NAME] = key.read_bytes()
    source = ctx.settings.source if ctx.settings is not None else None
    if source is not None and source.is_file():
        members[bk.SETTINGS_NAME] = source.read_bytes()
    return members


def make_backup(
    ctx: ServiceContext, actor: Actor, password: str | None, passphrase: str | None, kind: str
) -> Made:
    if kind not in ("full", "key"):
        raise bad_request("unknown backup kind", "kind")
    where = "key.backup" if kind == "key" else "backup.create"
    access.check(ctx, actor, PERMISSION, where)
    access.confirm_password(ctx, actor, password, PERMISSION, where)
    try:
        bk.check_passphrase(passphrase or "")
    except bk.BackupError as exc:
        raise bad_request(str(exc), "passphrase") from exc
    members = _members(ctx, kind)
    fp = _fingerprint(ctx.paths.key_path)
    blob = bk.encrypt(
        bk.pack(kind, members, {"app_version": APP_VERSION, "key_fingerprint": fp}), passphrase or ""
    )
    if bk.open_backup(blob, passphrase or "").members != members:  # verify before handing it out
        raise AppError(500, "backup_unverified", "The backup could not be verified. Nothing was saved.")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    filename = f"deid-key-{fp}.deidbak" if kind == "key" else f"deid-backup-{stamp}.deidbak"
    digest = hashlib.sha256(blob).hexdigest()
    with ctx.db.transaction() as s:
        if kind == "key":
            audit.append_event(s, "key.backed_up", "key", fp or "-", {"sha256": digest[:16]}, actor.user_id)
        else:
            details = {
                "type": "backup",
                "members": len(members),
                "key_fingerprint": fp,
                "sha256": digest[:16],
            }
            audit.append_event(s, "export.created", "backup", stamp, details, actor.user_id)
    return Made(blob, filename, digest, len(members), fp)


def cli_actor(ctx: ServiceContext, username: str, password: str) -> Actor:
    """The Custodian at the station's command line (no browser session). A wrong password counts towards
    the lockout as at sign-in."""
    with ctx.db.transaction() as s:
        user = repo.by_username(s, username)
        if user is None or user.disabled:
            raise forbidden()
        if sess.is_locked(user):
            raise AppError(423, "locked", "This account is locked. An Admin must unlock it.")
        if not pw.verify_password(user.pw_hash, password):
            sess.record_failure(user)
            audit.append_event(s, "access.denied", "permission", PERMISSION, {"route": "cli"}, user.id)
            ok = False
        else:
            ok = True
        roles = repo.roles_of(s, user.id)
    if not ok:
        raise AppError(403, "reauth_invalid", "User name or password is not correct.")
    actor = Actor(user.id, roles)
    if not has_permission(roles, PERMISSION):
        raise access.deny(ctx, actor, PERMISSION, "cli.backup")
    return actor


def _check_restorer(db_file: Path, username: str, password: str) -> str:
    db = Database(db_file)
    try:
        with db.session() as s:
            user = repo.by_username(s, username)
            if user is None or user.disabled or not pw.verify_password(user.pw_hash, password):
                raise AppError(403, "restore_denied", "User name or password is not correct in this backup.")
            if CUSTODIAN not in repo.roles_of(s, user.id):
                raise AppError(403, "restore_denied", "Only the Custodian may restore a backup.")
            return user.id
    finally:
        db.dispose()


def _write_private(path: Path, data: bytes) -> None:
    """Owner-only file (the key); on Windows the app_data ACL set by the installer applies."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


@dataclass(frozen=True)
class Restored:
    moved_to: Path
    key_fingerprint: str | None
    previous_fingerprint: str | None
    members: int


def restore(app_data_dir: Path, blob: bytes, passphrase: str, username: str, password: str) -> Restored:
    """Replace the station's database, key and anchor with the backup's. The app must be stopped."""
    contents = bk.open_backup(blob, passphrase)
    if contents.manifest.get("kind") != "full":
        raise AppError(422, "not_full_backup", "This is a key backup; restore needs a full backup.")
    members = contents.members
    app_data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app_data_dir) as tmp:
        staged = Path(tmp) / bk.DB_NAME
        staged.write_bytes(members[bk.DB_NAME])
        user_id = _check_restorer(staged, username, password)
    previous = _fingerprint(app_data_dir / bk.KEY_NAME)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    moved = app_data_dir / f"pre_restore_{stamp}"
    moved.mkdir()
    for name in (bk.DB_NAME, f"{bk.DB_NAME}-wal", f"{bk.DB_NAME}-shm", bk.KEY_NAME, audit_anchor.FILE_NAME):
        if (app_data_dir / name).exists():
            shutil.move(str(app_data_dir / name), str(moved / name))
    (app_data_dir / bk.DB_NAME).write_bytes(members[bk.DB_NAME])
    if bk.KEY_NAME in members:
        _write_private(app_data_dir / bk.KEY_NAME, members[bk.KEY_NAME])
    if bk.ANCHOR_NAME in members:
        (app_data_dir / audit_anchor.FILE_NAME).write_bytes(members[bk.ANCHOR_NAME])
    if bk.SETTINGS_NAME in members:
        (moved / "settings.from_backup.toml").write_bytes(members[bk.SETTINGS_NAME])
    db = init_db(app_data_dir / bk.DB_NAME)
    try:
        fp = _fingerprint(app_data_dir / bk.KEY_NAME)
        with db.transaction() as s:
            details = {
                "members": len(members),
                "key_fingerprint": fp,
                "created": contents.manifest.get("created"),
            }
            audit.append_event(s, "backup.restored", "backup", stamp, details, user_id)
    finally:
        db.dispose()
    return Restored(moved, fp, previous, len(members))
