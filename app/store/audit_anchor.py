"""Audit head anchor (D-030, D-055): the id and hash of the newest committed audit event, kept in a small
file next to the database (``app_data/audit_head``).

The hash chain proves that no row was changed or removed from the middle. Removing rows from the end leaves
a valid, shorter chain. The anchor catches that: ``check`` fails when the anchored event is gone or has a
different hash. The file is advanced after every commit that added an audit event (``Database`` wires
this) and never moves backwards. A crash between the commit and the file write leaves the anchor one step
behind, which still checks as valid.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock

SESSION_KEY = "audit_head"  # session.info key set by audit.append_event: (id, hash)
FILE_NAME = "audit_head"


def _lock(path: Path) -> FileLock:
    return FileLock(str(path) + ".lock", timeout=30)


def read(path: Path) -> tuple[int, str] | None:
    try:
        data = json.loads(path.read_text(encoding="ascii"))
        return int(data["id"]), str(data["hash"])
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("audit head anchor file is damaged") from exc


def write(path: Path, event_id: int, event_hash: str) -> None:
    """Replace the anchor (used by advance, and by restore for the restored database)."""
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="ascii") as fh:
        json.dump({"id": event_id, "hash": event_hash}, fh)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def advance(path: Path, event_id: int, event_hash: str) -> None:
    """Move the anchor forward to this event; an older event (another writer got there first) is ignored."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock(path):
        try:
            current = read(path)
        except ValueError:
            current = None  # a damaged file is replaced; check() would have reported it
        if current is None or event_id > current[0]:
            write(path, event_id, event_hash)


@dataclass(frozen=True)
class AnchorCheck:
    status: str  # "ok" | "missing" | "damaged" | "truncated"
    message: str


def check(path: Path, last_id: int | None, hash_at: dict[int, str]) -> AnchorCheck:
    """Compare the anchor with the database. ``last_id`` is the newest audit row id (None if no rows) and
    ``hash_at`` holds the stored hash of the anchored id when that row exists."""
    try:
        anchor = read(path)
    except ValueError as exc:
        return AnchorCheck("damaged", str(exc))
    if anchor is None:
        if last_id is None:
            return AnchorCheck("ok", "no audit events yet")
        return AnchorCheck("missing", "no audit head anchor yet; it is written at the next audit event")
    anchor_id, anchor_hash = anchor
    if last_id is None or anchor_id > last_id:
        missing = f"audit rows after event {last_id or 0} are missing (anchor {anchor_id})"
        return AnchorCheck("truncated", missing)
    if hash_at.get(anchor_id) != anchor_hash:
        return AnchorCheck("truncated", f"audit event {anchor_id} does not match the anchor")
    return AnchorCheck("ok", f"anchor at event {anchor_id}, newest {last_id}")
