"""Backup, key backup and restore (SPEC §15.4, §15.6; D-054; T17 kept). TR-INST-03. Synthetic data only."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.errors import AppError
from app.services.maintenance import backup as svc
from app.store import audit, audit_anchor
from app.store import backup as bk
from app.store.db import init_db
from app.store.models.audit import AuditEvent
from tests.api.conftest import BAD_GUESS, Station

PASSPHRASE = "Synthetic backup phrase 2026"  # noqa: S105 - synthetic test passphrase
Staffed = tuple[Station, dict[str, TestClient]]


def _actions(station: Station) -> list[str]:
    with station.ctx.db.session() as s:
        return [e.action for e in s.query(AuditEvent).order_by(AuditEvent.id)]


def test_container_round_trip_and_tamper() -> None:
    plain = bk.pack("key", {bk.KEY_NAME: b"ab" * 32}, {"key_fingerprint": "f" * 16})
    blob = bk.encrypt(plain, PASSPHRASE)
    assert b"ab" * 8 not in blob and b"manifest" not in blob  # nothing readable without the passphrase
    contents = bk.open_backup(blob, PASSPHRASE)
    assert contents.members == {bk.KEY_NAME: b"ab" * 32} and contents.manifest["kind"] == "key"
    with pytest.raises(bk.BackupError, match="wrong passphrase"):
        bk.open_backup(blob, "Another phrase 2026!")
    for index in (10, len(blob) // 2, len(blob) - 1):  # header, body and tag
        damaged = bytearray(blob)
        damaged[index] ^= 0x01
        with pytest.raises(bk.BackupError):
            bk.open_backup(bytes(damaged), PASSPHRASE)
    with pytest.raises(bk.BackupError, match="not a De-identification Station backup"):
        bk.open_backup(b"PK\x03\x04 a plain zip", PASSPHRASE)
    with pytest.raises(bk.BackupError, match="at least 12"):
        bk.encrypt(plain, "short")


def test_key_backup_from_the_ui(staffed: Staffed) -> None:
    station, clients = staffed
    cust = clients["custodian"]
    password = station.passwords["custodian1"]
    assert cust.post("/api/key/backup", json={"password": BAD_GUESS}).json()["error"] == "reauth_invalid"
    r = cust.post("/api/key/backup", json={"password": password, "passphrase": "short"})
    assert r.status_code == 400
    r = cust.post("/api/key/backup", json={"password": password, "passphrase": PASSPHRASE})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/octet-stream"
    fp = cust.get("/api/key/fingerprint").json()["key_fingerprint"]
    assert f'filename="deid-key-{fp}.deidbak"' in r.headers["content-disposition"]
    assert r.headers["x-backup-sha256"] == hashlib.sha256(r.content).hexdigest()
    contents = bk.open_backup(r.content, PASSPHRASE)
    assert contents.members[bk.KEY_NAME] == station.ctx.paths.key_path.read_bytes()
    assert station.ctx.paths.key_path.read_text(encoding="ascii") not in r.text
    assert "key.backed_up" in _actions(station)


def test_full_backup_from_the_ui_and_roles(staffed: Staffed) -> None:
    station, clients = staffed
    for role in ("admin", "operator", "reviewer", "auditor"):
        r = clients[role].post("/api/backup", json={"password": "x", "passphrase": PASSPHRASE})
        assert r.status_code == 403, role
    cust = clients["custodian"]
    r = cust.post("/api/backup", json={"password": station.passwords["custodian1"], "passphrase": PASSPHRASE})
    assert r.status_code == 200, r.text
    contents = bk.open_backup(r.content, PASSPHRASE)
    assert set(contents.members) >= {bk.DB_NAME, bk.KEY_NAME, bk.ANCHOR_NAME}
    assert contents.manifest["kind"] == "full" and contents.manifest["key_fingerprint"]
    assert contents.members[bk.DB_NAME].startswith(b"SQLite format 3\x00")
    assert "export.created" in _actions(station)


def _full_backup(station: Station) -> bytes:
    actor = svc.cli_actor(station.ctx, "custodian1", station.passwords["custodian1"])
    return svc.make_backup(station.ctx, actor, station.passwords["custodian1"], PASSPHRASE, "full").blob


def test_restore_replaces_and_keeps_the_old_files(staffed: Staffed, tmp_path: Path) -> None:
    station, _clients = staffed
    blob = _full_backup(station)
    app_data = tmp_path / "new_station" / "app_data"
    app_data.mkdir(parents=True)
    (app_data / "app.db").write_bytes(b"old database")
    (app_data / "secret.key").write_text("00" * 32, encoding="ascii")
    with pytest.raises(AppError, match="not correct"):
        svc.restore(app_data, blob, PASSPHRASE, "custodian1", BAD_GUESS)
    with pytest.raises(AppError, match="Only the Custodian"):
        svc.restore(app_data, blob, PASSPHRASE, "admin1", station.passwords["admin1"])
    with pytest.raises(bk.BackupError):
        svc.restore(app_data, blob, "Wrong phrase 2026!!", "custodian1", station.passwords["custodian1"])
    assert (app_data / "app.db").read_bytes() == b"old database"  # nothing changed by a refused restore
    done = svc.restore(app_data, blob, PASSPHRASE, "custodian1", station.passwords["custodian1"])
    assert (done.moved_to / "app.db").read_bytes() == b"old database"
    assert (app_data / "secret.key").read_bytes() == station.ctx.paths.key_path.read_bytes()
    assert done.key_fingerprint != done.previous_fingerprint
    db = init_db(app_data / "app.db")
    try:
        with db.session() as s:
            assert audit.verify_chain(s).ok
            assert audit.check_anchor(s, db.anchor_path).status == "ok"
            last = s.query(AuditEvent).order_by(AuditEvent.id.desc()).first()
            assert last is not None and last.action == "backup.restored"
    finally:
        db.dispose()
    assert audit_anchor.read(app_data / audit_anchor.FILE_NAME) is not None


def test_key_backup_cannot_be_restored_as_full(staffed: Staffed, tmp_path: Path) -> None:
    station, _clients = staffed
    actor = svc.cli_actor(station.ctx, "custodian1", station.passwords["custodian1"])
    blob = svc.make_backup(station.ctx, actor, station.passwords["custodian1"], PASSPHRASE, "key").blob
    with pytest.raises(AppError, match="key backup"):
        svc.restore(tmp_path / "x", blob, PASSPHRASE, "custodian1", station.passwords["custodian1"])


def test_cli_actor_refuses_non_custodians_and_counts_failures(staffed: Staffed) -> None:
    station, _clients = staffed
    with pytest.raises(AppError) as denied:
        svc.cli_actor(station.ctx, "admin1", station.passwords["admin1"])
    assert denied.value.status == 403 and "access.denied" in _actions(station)
    with pytest.raises(AppError, match="not correct"):
        svc.cli_actor(station.ctx, "custodian1", BAD_GUESS)


def test_cli_backup_then_restore(staffed: Staffed, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                 capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    from app.__main__ import main as cli
    from app.cli_backup import HostProbe

    station, _clients = staffed
    password = station.passwords["custodian1"]
    usb = tmp_path / "usb"
    usb.mkdir()
    monkeypatch.setenv("DEID_DATA_ROOT", str(station.root))
    answers = iter([password, PASSPHRASE, "different phrase 2026"])
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": next(answers))
    assert cli(["backup", "--to", str(usb), "--username", "custodian1"]) == 2  # passphrases differ
    assert list(usb.iterdir()) == []
    answers = iter([password, PASSPHRASE, PASSPHRASE])
    assert cli(["backup", "--to", str(usb), "--username", "custodian1"]) == 0
    [saved] = list(usb.glob("deid-backup-*.deidbak"))
    out = capsys.readouterr().out
    assert "Backup verified" in out and password not in out and PASSPHRASE not in out
    answers = iter([password, PASSPHRASE, PASSPHRASE])
    assert cli(["backup", "--to", str(usb), "--username", "custodian1", "--key-only"]) == 0
    assert len(list(usb.glob("deid-key-*.deidbak"))) == 1

    monkeypatch.setattr(HostProbe, "port_free", lambda _self, _port: False)
    assert cli(["restore", "--from", str(saved), "--username", "custodian1"]) == 1  # app running
    assert "Stop the app first" in capsys.readouterr().err
    monkeypatch.setattr(HostProbe, "port_free", lambda _self, _port: True)
    station.ctx.db.dispose()
    answers = iter([PASSPHRASE, password])
    assert cli(["restore", "--from", str(saved), "--username", "custodian1"]) == 0
    assert "Restored" in capsys.readouterr().out
    assert list((station.root / "app_data").glob("pre_restore_*/app.db"))
