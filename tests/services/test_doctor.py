"""``python -m app doctor`` (SPEC §15.4; T22 self-check part; TR-INST-01..04) and the audit head anchor
(D-030, D-055). OS probes are faked; the database, folders and audit log are real."""

from __future__ import annotations

import datetime as dt
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from app.config import Settings, build_settings
from app.services.context import ServiceContext
from app.services.maintenance import doctor, doctor_data
from app.services.maintenance.host import HostProbe
from app.store import audit, audit_anchor


@dataclass
class FakeProbe(HostProbe):
    platform: str = "win32"
    acl: list[str] | None = field(default_factory=lambda: ["DESKTOP\\deidstation", "BUILTIN\\Administrators",
                                                           "NT AUTHORITY\\SYSTEM"])  # fmt: skip
    encrypted: bool | None = True
    free: bool = True
    ours: bool = False

    def acl_principals(self, path: Path) -> list[str] | None:
        return self.acl

    def encryption(self, path: Path) -> bool | None:
        return self.encrypted

    def port_free(self, port: int) -> bool:
        return self.free

    def our_app_on_port(self, port: int) -> bool:
        return self.ours

    def free_gb(self, path: Path) -> float | None:
        return 120.0


def _settings(root: Path) -> Settings:
    for name in ("inbox", "output", "app_data", "backups", "logs"):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "app_data").chmod(0o700)
    return build_settings({"data_root": str(root)})


def _with_events(settings: Settings, n: int = 3) -> ServiceContext:
    ctx = ServiceContext.from_settings(settings)
    for _ in range(n):
        with ctx.db.transaction() as s:
            audit.append_event(s, "auth.login_success", "user", "u1", {})
    return ctx


def _levels(lines: list[doctor.Line]) -> dict[str, str]:
    return {line.name: line.level for line in lines}


def test_healthy_station_all_pass(tmp_path: Path) -> None:
    settings = _settings(tmp_path / "data")
    _with_events(settings).db.dispose()
    lines = doctor.run_checks(settings, tmp_path, FakeProbe())
    assert [str(x) for x in lines if x.level != doctor.PASS] == []
    names = _levels(lines)
    for name in ("python", "packages", "OCR models", "spaCy model", "data folder", "app_data permissions",
                 "cloud sync", "encryption", "disk space", "port", "SQLite", "database integrity",
                 "migrations", "audit chain", "audit head", "key", "clock"):  # fmt: skip
        assert names.get(name) == doctor.PASS, name


def test_fresh_install_before_first_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = _settings(tmp_path / "data")
    assert doctor.main(settings, tmp_path, FakeProbe()) == 0
    out = capsys.readouterr().out
    assert "PASS  database: not created yet" in out and "PASS  key: not created yet" in out
    assert not settings.db_path.exists() and not (settings.app_data_dir / "secret.key").exists()  # read-only


def test_fail_and_warn_lines(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = _settings(tmp_path / "data")
    probe = FakeProbe(acl=["Everyone", "BUILTIN\\Users", "NT AUTHORITY\\SYSTEM"], encrypted=False, free=False)
    assert doctor.main(settings, tmp_path, probe) == 1
    lines = _levels(doctor.run_checks(settings, tmp_path, probe))
    assert lines["app_data permissions"] == doctor.FAIL
    assert lines["encryption"] == doctor.WARN
    assert lines["port"] == doctor.FAIL
    assert "FAIL  port: port 8765 in use by another program" in capsys.readouterr().out
    assert _levels(doctor.check_port(settings, FakeProbe(free=False, ours=True)))["port"] == doctor.PASS
    unknown = doctor.check_encryption(settings, FakeProbe(encrypted=None))[0]
    assert unknown.level == doctor.WARN and "administrator" in unknown.message


def test_missing_data_folder(tmp_path: Path) -> None:
    settings = build_settings({"data_root": str(tmp_path / "gone")})
    lines = _levels(doctor.run_checks(settings, tmp_path, FakeProbe()))
    assert lines["data folder"] == doctor.FAIL


@pytest.mark.parametrize(
    "path",
    [
        "C:/Users/x/OneDrive/DeidData",
        "/Users/x/Library/Mobile Documents/com~apple~CloudDocs/d",
        "/Users/x/Library/CloudStorage/GoogleDrive-a/d",
        "D:/Dropbox/DeidData",
    ],  # fmt: skip
)
def test_cloud_synced_paths(path: str) -> None:
    assert doctor.is_cloud_synced(Path(path), env={})


def test_onedrive_env_root_and_plain_paths() -> None:
    assert doctor.is_cloud_synced(Path("C:/Sync/Work/DeidData"), env={"OneDriveCommercial": "C:/Sync/Work"})
    assert not doctor.is_cloud_synced(Path("D:/DeidData"), env={"OneDrive": "C:/Users/x/OneDrive"})


def test_cloud_check_fails(tmp_path: Path) -> None:
    settings = _settings(tmp_path / "OneDrive" / "data")
    assert _levels(doctor.check_cloud(settings, tmp_path, env={}))["cloud sync"] == doctor.FAIL


def test_unix_permissions(tmp_path: Path) -> None:
    settings = _settings(tmp_path / "data")
    probe = FakeProbe(platform="darwin")
    if (settings.app_data_dir.stat().st_mode & 0o077) == 0:  # chmod is honoured (macOS, Linux)
        assert doctor_data.check_permissions(settings, probe)[0].level == doctor.PASS
        settings.app_data_dir.chmod(0o755)
        assert doctor_data.check_permissions(settings, probe)[0].level == doctor.FAIL


def test_clock() -> None:
    now = dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.UTC)
    assert doctor_data.check_clock(now, None)[0].level == doctor.PASS
    assert doctor_data.check_clock(now.replace(year=2001), None)[0].level == doctor.FAIL
    later = (now + dt.timedelta(hours=2)).isoformat()
    assert doctor_data.check_clock(now, later)[0].level == doctor.FAIL


def test_anchor_advances_on_commit_only(tmp_path: Path) -> None:
    ctx = _with_events(_settings(tmp_path / "data"), 2)
    head = audit_anchor.read(ctx.db.anchor_path)
    with ctx.db.session() as s:
        last = s.scalars(audit.select(audit.AuditEvent).order_by(audit.AuditEvent.id.desc())).first()
    assert last is not None and head == (last.id, last.hash)
    with pytest.raises(RuntimeError), ctx.db.transaction() as s:
        audit.append_event(s, "auth.login_success", "user", "u1", {})
        raise RuntimeError("roll back")
    assert audit_anchor.read(ctx.db.anchor_path) == head
    audit_anchor.advance(ctx.db.anchor_path, 1, "older")  # never moves backwards
    assert audit_anchor.read(ctx.db.anchor_path) == head
    ctx.db.dispose()


def test_tail_truncation_is_caught(tmp_path: Path) -> None:
    settings = _settings(tmp_path / "data")
    ctx = _with_events(settings, 4)
    ctx.db.dispose()
    con = sqlite3.connect(settings.db_path)
    for (name,) in con.execute(
        "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='audit_events'"
    ):
        con.execute(f'DROP TRIGGER "{name}"')
    con.execute("DELETE FROM audit_events WHERE id = (SELECT max(id) FROM audit_events)")
    con.commit()
    con.close()
    lines = _levels(doctor_data.check_database(settings))
    assert lines["audit chain"] == doctor.PASS  # the shorter chain is still valid ...
    assert lines["audit head"] == doctor.FAIL  # ... but the anchor catches the missing tail


def test_missing_and_damaged_anchor(tmp_path: Path) -> None:
    settings = _settings(tmp_path / "data")
    ctx = _with_events(settings, 1)
    ctx.db.dispose()
    anchor = settings.app_data_dir / audit_anchor.FILE_NAME
    anchor.unlink()
    assert _levels(doctor_data.check_database(settings))["audit head"] == doctor.WARN
    anchor.write_text("not json", encoding="ascii")
    assert _levels(doctor_data.check_database(settings))["audit head"] == doctor.FAIL
