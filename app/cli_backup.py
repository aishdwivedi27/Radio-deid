"""``python -m app backup`` and ``restore`` (SPEC §15.4; INSTALL_GUIDE Part E; D-054). TR-INST-03.

Run on the station by the Custodian. Passwords and the passphrase are read without echo; nothing secret
is printed. ``backup --to <folder>`` writes ``deid-backup-<time>.deidbak`` (``--key-only``:
``deid-key-<fingerprint>.deidbak``), reads it back and verifies it. ``restore --from <file>`` needs the app
stopped; the files it replaces are kept in ``app_data/pre_restore_<time>/``. ``restore --key-only`` puts
the key back from a key backup onto a station that has none (``key_restore``).
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import sys
from pathlib import Path

from app.auth.errors import AppError
from app.config import load_settings
from app.services.context import ServiceContext
from app.services.maintenance import backup as svc
from app.services.maintenance import key_restore
from app.services.maintenance.host import HostProbe
from app.services.startup import install_log_filter
from app.store import backup as bk


def _err(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def _passphrase() -> str | None:
    first = getpass.getpass("Backup passphrase (12 or more characters): ")
    if getpass.getpass("Type the passphrase again: ") != first:
        print("The two passphrases are different. Nothing was saved.", file=sys.stderr)
        return None
    return first


def backup(args: argparse.Namespace) -> int:
    if not args.to:
        return _err("backup needs --to <folder>")
    folder = Path(args.to)
    if not folder.is_dir():
        return _err(f"Folder not found: {folder} (is the USB drive connected?)")
    install_log_filter()
    ctx = ServiceContext.from_settings(load_settings())
    try:
        username = args.username or input("Custodian user name: ")
        password = getpass.getpass("Custodian password: ")
        passphrase = _passphrase()
        if passphrase is None:
            return 2
        actor = svc.cli_actor(ctx, username, password)
        made = svc.make_backup(ctx, actor, password, passphrase, "key" if args.key_only else "full")
    except AppError as exc:
        return _err(exc.message)
    finally:
        ctx.db.dispose()
    target = folder / made.filename
    target.write_bytes(made.blob)
    written = target.read_bytes()
    if hashlib.sha256(written).hexdigest() != made.sha256:
        return _err("The file on the drive does not match. Try another drive.")
    bk.open_backup(written, passphrase)
    print(f"Backup verified: {target} ({made.members} file(s), SHA-256 {made.sha256})")
    return 0


def restore(args: argparse.Namespace) -> int:
    if not args.from_file:
        return _err("restore needs --from <file>")
    source = Path(args.from_file)
    if not source.is_file():
        return _err(f"File not found: {source}")
    settings = load_settings()
    if not HostProbe().port_free(settings.port):
        return _err("Stop the app first (Stop De-identification Station), then run restore again.")
    install_log_filter()
    if args.key_only:
        return _restore_key(settings.app_data_dir, source)
    passphrase = getpass.getpass("Backup passphrase: ")
    username = args.username or input("Custodian user name (as in the backup): ")
    password = getpass.getpass("Custodian password (as in the backup): ")
    try:
        done = svc.restore(settings.app_data_dir, source.read_bytes(), passphrase, username, password)
    except (AppError, bk.BackupError) as exc:
        return _err(getattr(exc, "message", str(exc)) + " Nothing was changed.")
    print(f"Restored {done.members} file(s). The replaced files are in {done.moved_to}.")
    if done.previous_fingerprint and done.previous_fingerprint != done.key_fingerprint:
        change = f"{done.previous_fingerprint} -> {done.key_fingerprint}"
        print(f"Key fingerprint changed: {change}. Check the key register.")
    print("Run 'python -m app doctor', then start the app.")
    return 0


def _restore_key(app_data_dir: Path, source: Path) -> int:
    """``restore --from <key backup> --key-only``: only onto a station without a key (D-062)."""
    if (app_data_dir / bk.KEY_NAME).exists():
        return _err("This station already has a key. Nothing was changed.")
    passphrase = getpass.getpass("Key backup passphrase: ")
    username = password = None
    if key_restore.needs_custodian(app_data_dir):
        username = input("Custodian user name (on this station): ")
        password = getpass.getpass("Custodian password: ")
    try:
        done = key_restore.restore_key(app_data_dir, source.read_bytes(), passphrase, username, password)
    except (AppError, bk.BackupError) as exc:
        return _err(getattr(exc, "message", str(exc)))
    print(f"Key restored. Fingerprint {done.key_fingerprint}: check it against the key register.")
    if not done.audited:
        print("First-run setup will use this key instead of making a new one.")
    print("Run 'python -m app doctor', then start the app.")
    return 0
