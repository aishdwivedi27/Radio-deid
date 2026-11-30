"""Doctor checks on the data folders, database, audit log, key and clock (SPEC §15.4). Read-only."""

from __future__ import annotations

import datetime as dt
import sqlite3
import stat
from pathlib import Path

from sqlalchemy import func, select

from app.config import Settings
from app.services.maintenance.doctor_line import FAIL, PASS, WARN, Line
from app.services.maintenance.host import HostProbe
from app.store import audit
from app.store.db import Database, current_revision, head_revision
from app.store.models.audit import AuditEvent

MIN_SQLITE = (3, 35, 0)  # ALTER TABLE ... DROP COLUMN (migration 0003)
FOLDERS = ("inbox", "output", "app_data", "backups", "logs")
OPEN_PRINCIPALS = ("everyone", "users", "authenticated users", "guests", "builtin\\users", "interactive")
MIN_YEAR, MAX_YEAR = 2025, 2100


def check_folders(settings: Settings) -> list[Line]:
    root = settings.data_root
    if not root.is_dir():
        return [Line(FAIL, "data folder", f"{root} not found (is the data drive connected?)")]
    probe = root / ".doctor_write_test"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError:
        return [Line(FAIL, "data folder", f"{root} is not writable")]
    folders = {"inbox": settings.inbox_dir, "output": settings.output_root, "app_data": settings.app_data_dir,
               "backups": settings.backups_dir, "logs": settings.logs_dir}  # fmt: skip
    missing = [name for name in FOLDERS if not folders[name].is_dir()]
    if missing:
        return [Line(FAIL, "data folders", "missing: " + ", ".join(missing) + " (rerun the installer)")]
    return [Line(PASS, "data folder", f"{root} writable; {', '.join(FOLDERS)} present")]


def check_permissions(settings: Settings, probe: HostProbe) -> list[Line]:
    path = settings.app_data_dir
    if not path.is_dir():
        return [Line(FAIL, "app_data permissions", "app_data folder missing")]
    if probe.platform == "win32":
        names = probe.acl_principals(path)
        if names is None:
            return [Line(WARN, "app_data permissions", "could not read the folder permissions (icacls)")]
        open_to = sorted({n for n in names if n.lower() in OPEN_PRINCIPALS or n.lower().endswith("\\users")})
        if open_to:
            message = "open to: " + ", ".join(open_to) + " (rerun the installer)"
            return [Line(FAIL, "app_data permissions", message)]
        return [Line(PASS, "app_data permissions", "only " + ", ".join(sorted(set(names))))]
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        return [Line(FAIL, "app_data permissions", f"mode {mode:o}; must be 700 (chmod 700)")]
    return [Line(PASS, "app_data permissions", "mode 700")]


def _sqlite_version() -> Line:
    have = sqlite3.sqlite_version_info
    if have < MIN_SQLITE:
        return Line(FAIL, "SQLite", f"{sqlite3.sqlite_version} is too old (need 3.35 or later)")
    return Line(PASS, "SQLite", f"{sqlite3.sqlite_version} (embedded)")


def _integrity(db_path: Path) -> Line:
    uri = f"file:{db_path.as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        result = conn.execute("PRAGMA integrity_check").fetchone()
    if result and result[0] == "ok":
        return Line(PASS, "database integrity", "PRAGMA integrity_check ok")
    return Line(FAIL, "database integrity", "integrity check failed: restore from the latest backup")


def _audit_lines(db: Database) -> list[Line]:
    with db.session() as s:
        chain = audit.verify_chain(s)
        anchor = audit.check_anchor(s, db.anchor_path)
    lines = [
        Line(PASS, "audit chain", f"{chain.checked} events, chain valid")
        if chain.ok
        else Line(FAIL, "audit chain", f"broken at event {chain.first_bad_id}: contact the consultant")
    ]
    level = {"ok": PASS, "missing": WARN}.get(anchor.status, FAIL)
    lines.append(Line(level, "audit head", anchor.message))
    return lines


def check_database(settings: Settings) -> list[Line]:
    lines = [_sqlite_version()]
    db_path = settings.db_path
    if not db_path.is_file():
        return [*lines, Line(PASS, "database", "not created yet (the first start creates it)")]
    lines.append(_integrity(db_path))
    db = Database(db_path)
    try:
        current, head = current_revision(db), head_revision()
        if current == head:
            lines.append(Line(PASS, "migrations", f"database at {current}"))
        else:
            message = f"database at {current}, app expects {head} (start the app to upgrade it)"
            lines.append(Line(WARN, "migrations", message))
            return lines
        lines += _audit_lines(db)
    finally:
        db.dispose()
    return lines


def check_key(settings: Settings, probe: HostProbe) -> list[Line]:
    key = settings.app_data_dir / "secret.key"
    if not key.is_file():
        return [Line(PASS, "key", "not created yet (the Custodian creates it at first run)")]
    if probe.platform != "win32" and stat.S_IMODE(key.stat().st_mode) & 0o077:
        return [Line(FAIL, "key", "secret.key is readable by other users (chmod 600)")]
    return [Line(PASS, "key", "present; back it up to two encrypted USB drives (guide C5)")]


def check_clock(now: dt.datetime, newest_event_ts: str | None) -> list[Line]:
    if not MIN_YEAR <= now.year <= MAX_YEAR:
        return [Line(FAIL, "clock", f"system date {now.date()} is not plausible: set the date and time")]
    if newest_event_ts:
        newest = dt.datetime.fromisoformat(newest_event_ts)
        if newest - now > dt.timedelta(minutes=10):
            return [Line(FAIL, "clock", "the clock is behind the newest audit event: set the date and time")]
    return [Line(PASS, "clock", now.isoformat(timespec="seconds"))]


def check_clock_now(settings: Settings | None = None) -> list[Line]:
    newest: str | None = None
    if settings is not None and settings.db_path.is_file():
        db = Database(settings.db_path)
        try:
            with db.session() as s:
                last_id = s.scalar(select(func.max(AuditEvent.id)))
                row = s.get(AuditEvent, last_id) if last_id is not None else None
                newest = row.ts if row is not None else None
        finally:
            db.dispose()
    return check_clock(dt.datetime.now().astimezone(), newest)
