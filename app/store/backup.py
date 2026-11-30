"""Encrypted backup files (SPEC §15.4, §15.6; D-054). TR-INST-03.

A ``.deidbak`` file is a zip in memory, encrypted with a passphrase:

    b"DEIDBAK1" | scrypt n (4 bytes, big-endian) | r (1) | p (1) | salt (16) | nonce (12)
        | AES-256-GCM ciphertext

The header is the GCM associated data, so changing any byte of the file (header or body) makes decryption
fail. The zip holds ``manifest.json`` (format, kind, creation time, app version, key fingerprint, the
SHA-256 of every other member) and the members themselves:

- kind ``full``: ``app.db`` (a consistent copy made with SQLite's online backup API while the app may be
  running), ``secret.key`` (if created), ``settings.toml`` (if given), and ``audit_head`` (the anchor of
  the copied database, not the live one).
- kind ``key``: ``secret.key`` only.

Nothing in this module logs or prints; callers report counts and fingerprints only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import sqlite3
import struct
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"DEIDBAK1"
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1  # about 32 MB of memory and well under a second per attempt
_HEADER = struct.Struct(">8sIBB16s12s")
FORMAT = 1
MIN_PASSPHRASE = 12
DB_NAME, KEY_NAME, SETTINGS_NAME, ANCHOR_NAME, MANIFEST_NAME = (
    "app.db", "secret.key", "settings.toml", "audit_head", "manifest.json",
)  # fmt: skip


class BackupError(ValueError):
    """Wrong passphrase, damaged file, or a manifest that does not match its members."""


@dataclass(frozen=True)
class Contents:
    manifest: dict[str, object]
    members: dict[str, bytes]


def check_passphrase(passphrase: str) -> None:
    if len(passphrase) < MIN_PASSPHRASE:
        raise BackupError(f"the backup passphrase must be at least {MIN_PASSPHRASE} characters")


def _derive(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(passphrase.encode("utf-8"))


def encrypt(plain: bytes, passphrase: str) -> bytes:
    check_passphrase(passphrase)
    salt, nonce = os.urandom(16), os.urandom(12)
    header = _HEADER.pack(MAGIC, SCRYPT_N, SCRYPT_R, SCRYPT_P, salt, nonce)
    key = _derive(passphrase, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return header + AESGCM(key).encrypt(nonce, plain, header)


def decrypt(blob: bytes, passphrase: str) -> bytes:
    if len(blob) < _HEADER.size or not blob.startswith(MAGIC):
        raise BackupError("this is not a De-identification Station backup file")
    header = blob[: _HEADER.size]
    _magic, n, r, p, salt, nonce = _HEADER.unpack(header)
    if not (2 <= n <= 2**20 and n & (n - 1) == 0 and 1 <= r <= 16 and 1 <= p <= 4):
        raise BackupError("the backup file header is damaged")
    key = _derive(passphrase, salt, n, r, p)
    try:
        return AESGCM(key).decrypt(nonce, blob[_HEADER.size :], header)
    except InvalidTag as exc:
        raise BackupError("wrong passphrase, or the backup file is damaged") from exc


def sqlite_snapshot(db_path: Path) -> bytes:
    """A consistent copy of a live database (SQLite online backup API)."""
    fd, tmp = tempfile.mkstemp(suffix=".db", dir=db_path.parent)
    os.close(fd)
    try:
        src = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return Path(tmp).read_bytes()
    finally:
        Path(tmp).unlink(missing_ok=True)


def snapshot_head(db_bytes: bytes) -> bytes | None:
    """The audit head anchor for a database copy: its newest event id and hash, as the anchor file."""
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        Path(tmp).write_bytes(db_bytes)
        con = sqlite3.connect(tmp)
        try:
            row = con.execute("SELECT id, hash FROM audit_events ORDER BY id DESC LIMIT 1").fetchone()
        finally:
            con.close()
    finally:
        Path(tmp).unlink(missing_ok=True)
    return None if row is None else json.dumps({"id": row[0], "hash": row[1]}).encode("ascii")


def pack(kind: str, members: dict[str, bytes], info: dict[str, object]) -> bytes:
    manifest = {
        "format": FORMAT,
        "kind": kind,
        "created": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        **info,
        "members": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(members.items())},
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(MANIFEST_NAME, json.dumps(manifest, indent=2, sort_keys=True))
        for name, data in sorted(members.items()):
            zf.writestr(name, data)
    return buf.getvalue()


def unpack(plain: bytes) -> Contents:
    try:
        with zipfile.ZipFile(io.BytesIO(plain)) as zf:
            manifest = json.loads(zf.read(MANIFEST_NAME))
            listed: dict[str, str] = manifest["members"]
            names = set(zf.namelist()) - {MANIFEST_NAME}
            if names != set(listed):
                raise BackupError("the backup members do not match its manifest")
            members = {name: zf.read(name) for name in names}
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise BackupError("the backup content is damaged") from exc
    for name, digest in listed.items():
        if hashlib.sha256(members[name]).hexdigest() != digest:
            raise BackupError(f"backup member {name} does not match its checksum")
    if manifest.get("format") != FORMAT or manifest.get("kind") not in ("full", "key"):
        raise BackupError("unsupported backup format")
    return Contents(manifest, members)


def open_backup(blob: bytes, passphrase: str) -> Contents:
    return unpack(decrypt(blob, passphrase))
