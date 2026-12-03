"""``restore --key-only``: the key back from a key backup, never over an existing key (ADMIN_GUIDE §6; D-062).
TR-INST-03, TR-SEC-03.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.errors import AppError
from app.services.maintenance import backup as svc
from app.services.maintenance import key_restore
from app.store import backup as bk
from app.store.models.audit import AuditEvent
from tests.api.conftest import BAD_GUESS, Station

PASSPHRASE = "Synthetic backup phrase 2026"  # noqa: S105 - synthetic test passphrase
Staffed = tuple[Station, dict[str, TestClient]]


def _backup(station: Station, kind: str) -> bytes:
    password = station.passwords["custodian1"]
    actor = svc.cli_actor(station.ctx, "custodian1", password)
    return svc.make_backup(station.ctx, actor, password, PASSPHRASE, kind).blob


def _key_events(station: Station) -> list[tuple[str, str | None]]:
    with station.ctx.db.session() as s:
        rows = s.query(AuditEvent).filter(AuditEvent.action == "key.restored").order_by(AuditEvent.id)
        return [(e.target_id, e.user_id) for e in rows]


def test_refuses_a_full_backup_and_an_existing_key(staffed: Staffed) -> None:
    station, _c = staffed
    app_data, key = station.ctx.paths.app_data_dir, station.ctx.paths.key_path
    before = key.read_bytes()
    with pytest.raises(AppError, match="full backup") as err:
        key_restore.restore_key(app_data, _backup(station, "full"), PASSPHRASE)
    assert err.value.code == "not_key_backup"
    with pytest.raises(AppError) as err:
        key_restore.restore_key(app_data, _backup(station, "key"), PASSPHRASE, "custodian1", "x")
    assert err.value.code == "key_exists" and key.read_bytes() == before
    with pytest.raises(bk.BackupError, match="wrong passphrase"):
        key_restore.restore_key(app_data, _backup(station, "key"), "Another phrase 2026!")


def test_lost_key_comes_back_for_this_stations_custodian(staffed: Staffed) -> None:
    station, _c = staffed
    app_data, key = station.ctx.paths.app_data_dir, station.ctx.paths.key_path
    blob, original = _backup(station, "key"), key.read_bytes()
    key.unlink()
    assert key_restore.needs_custodian(app_data)
    for user, password in (
        ("custodian1", BAD_GUESS),
        ("admin1", station.passwords["admin1"]),
        ("nobody", "x"),
    ):
        with pytest.raises(AppError) as err:
            key_restore.restore_key(app_data, blob, PASSPHRASE, user, password)
        assert err.value.code == "restore_denied" and not key.exists()
    done = key_restore.restore_key(app_data, blob, PASSPHRASE, "custodian1", station.passwords["custodian1"])
    assert key.read_bytes() == original and done.audited
    assert _key_events(station) == [(done.key_fingerprint, station.ids["custodian1"])]


def test_a_key_that_did_not_make_the_records_is_refused(
    staffed: Staffed, monkeypatch: pytest.MonkeyPatch
) -> None:
    station, _c = staffed
    app_data, key = station.ctx.paths.app_data_dir, station.ctx.paths.key_path
    blob = _backup(station, "key")
    key.unlink()
    monkeypatch.setattr(key_restore, "_record_fingerprints", lambda _db: {"0123456789abcdef"})
    with pytest.raises(AppError, match="another key") as err:
        key_restore.restore_key(app_data, blob, PASSPHRASE, "custodian1", station.passwords["custodian1"])
    assert err.value.code == "key_mismatch" and not key.exists() and _key_events(station) == []


def test_fresh_install_needs_only_the_passphrase(staffed: Staffed, tmp_path: Path) -> None:
    station, _c = staffed
    blob = _backup(station, "key")
    fresh = tmp_path / "fresh_app_data"
    assert not key_restore.needs_custodian(fresh)
    done = key_restore.restore_key(fresh, blob, PASSPHRASE)
    assert not done.audited and not (fresh / bk.DB_NAME).exists()
    assert (fresh / bk.KEY_NAME).read_bytes() == station.ctx.paths.key_path.read_bytes()


def test_cli_restore_key_only(
    staffed: Staffed, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    from app.__main__ import main as cli
    from app.cli_backup import HostProbe

    station, _c = staffed
    saved = tmp_path / "deid-key.deidbak"
    saved.write_bytes(_backup(station, "key"))
    original = station.ctx.paths.key_path.read_bytes()
    monkeypatch.setenv("DEID_DATA_ROOT", str(station.root))
    monkeypatch.setattr(HostProbe, "port_free", lambda _self, _port: True)
    password = station.passwords["custodian1"]
    answers = iter([PASSPHRASE])
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": next(answers))
    assert cli(["restore", "--from", str(saved), "--key-only"]) == 1  # the station still has its key
    assert "already has a key" in capsys.readouterr().err
    station.ctx.paths.key_path.unlink()
    answers = iter([PASSPHRASE, password])
    monkeypatch.setattr("builtins.input", lambda _prompt="": "custodian1")
    assert cli(["restore", "--from", str(saved), "--key-only"]) == 0
    out = capsys.readouterr().out
    assert "Key restored" in out and password not in out and PASSPHRASE not in out
    assert station.ctx.paths.key_path.read_bytes() == original
