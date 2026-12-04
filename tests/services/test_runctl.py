"""Start/stop in the background, PID file, installed-layout settings lookup and audited migrations
(SPEC §15.2-15.6; INSTALL_GUIDE C1, D, F). Synthetic data only; the app binds to 127.0.0.1."""

from __future__ import annotations

import json
import os
import socket
import sqlite3
from pathlib import Path

import pytest
from alembic import command

from app.config import build_settings, default_settings_file
from app.services.maintenance import runctl
from app.services.maintenance.host import HostProbe
from app.services.maintenance.upgrade import upgrade_db
from app.store import audit
from app.store.db import Database, alembic_config, head_revision, init_db

REPO = Path(__file__).resolve().parents[2]


class FakeProbe:
    def __init__(self, ours: bool, free: bool) -> None:
        self.ours, self.free = ours, free

    def our_app_on_port(self, port: int) -> bool:
        return self.ours

    def port_free(self, port: int) -> bool:
        return self.free


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_port_free_ignores_time_wait_but_not_a_listener() -> None:  # TR-INST-01, TR-INST-03
    # The server closing first (as after every health probe) leaves its port in TIME_WAIT; on macOS and
    # Linux a plain bind() then fails for ~60 s, so stop timed out in CI while the app had already exited.
    listener = socket.socket()
    if os.name != "nt":  # as uvicorn's listener; accepted sockets (and their TIME_WAIT) inherit it
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = int(listener.getsockname()[1])
    assert not HostProbe().port_free(port)  # a live listener is in use
    client = socket.create_connection(("127.0.0.1", port))
    conn, _ = listener.accept()
    conn.close()  # server side closes first -> TIME_WAIT on the server port
    client.recv(1)
    client.close()
    listener.close()
    assert HostProbe().port_free(port)


def test_pid_file_round_trip(tmp_path: Path) -> None:
    settings = build_settings({"data_root": str(tmp_path), "port": 8765})
    path = runctl.write_pid(settings)
    assert runctl.read_pid(settings) == os.getpid() and path.parent == settings.logs_dir
    runctl.remove_pid(settings)
    assert not path.exists()


def test_stop_never_trusts_a_stale_pid(tmp_path: Path) -> None:
    settings = build_settings({"data_root": str(tmp_path), "port": 8765})
    settings.logs_dir.mkdir()
    runctl.pid_path(settings).write_text("999999 8765\n")
    result = runctl.stop(settings, FakeProbe(ours=False, free=True))  # type: ignore[arg-type]
    assert result.code == 0 and result.message == "not running" and not runctl.pid_path(settings).exists()
    result = runctl.stop(settings, FakeProbe(ours=True, free=False))  # type: ignore[arg-type]
    assert result.code == 1 and "missing" in result.message  # app answers but no PID file: nothing killed


def test_start_refuses_a_port_held_by_another_program(tmp_path: Path) -> None:
    settings = build_settings({"data_root": str(tmp_path), "port": 8765})
    probe = FakeProbe(ours=False, free=False)
    result = runctl.start(settings, REPO, probe, open_browser=False)  # type: ignore[arg-type]
    assert result.code == 1 and "another program" in result.message
    probe.ours = True
    assert runctl.start(settings, REPO, probe, open_browser=False).message.startswith("already running")  # type: ignore[arg-type]


def test_start_and_stop_the_real_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # TR-INST-01
    root = tmp_path / "data"
    (root / "inbox").mkdir(parents=True)
    port = _free_port()
    settings_file = tmp_path / "settings.toml"
    settings_file.write_text(f'data_root = "{root.as_posix()}"\nport = {port}\n', encoding="utf-8")
    monkeypatch.setenv("DEID_SETTINGS", str(settings_file))
    settings = build_settings({"data_root": str(root), "port": port})
    started = runctl.start(settings, REPO, open_browser=False, timeout=60)
    try:
        assert started.code == 0, (started.message, (settings.logs_dir / runctl.LOG_FILE).read_text())
        assert runctl.read_pid(settings) is not None
        log = (settings.logs_dir / runctl.LOG_FILE).read_text(encoding="utf-8", errors="replace")
        assert "database created at" in log
    finally:
        stopped = runctl.stop(settings)
    assert stopped.code == 0 and stopped.message == "stopped"
    assert not runctl.pid_path(settings).exists()
    probe = HostProbe()
    assert probe.port_free(port)  # free again for the next start (TIME_WAIT allowed, as uvicorn binds)
    assert not probe.our_app_on_port(port)


def test_installed_layout_finds_the_station_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_root = tmp_path / "DeidStation" / "app"
    app_root.mkdir(parents=True)
    station_settings = tmp_path / "DeidStation" / "settings.toml"
    station_settings.write_text('data_root = "x"\n')
    monkeypatch.chdir(tmp_path)
    assert default_settings_file({}, app_root) == Path("settings.toml")  # not a release: no VERSION file
    (app_root / "VERSION").write_text("1.0.0\n")
    assert default_settings_file({}, app_root) == station_settings
    assert default_settings_file({"DEID_SETTINGS": "other.toml"}, app_root) == Path("other.toml")
    Path("settings.toml").write_text('data_root = "y"\n')
    assert default_settings_file({}, app_root) == Path("settings.toml")  # the current folder wins


def test_migrations_are_audited_with_a_copy_first(tmp_path: Path) -> None:  # TR-INST-04
    settings = build_settings({"data_root": str(tmp_path), "port": 8765})
    first = upgrade_db(settings)
    assert first.before is None and first.after == head_revision() and first.snapshot is None
    assert not upgrade_db(settings).changed
    db = init_db(settings.db_path)
    with db.engine.begin() as conn:
        cfg = alembic_config()
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0006")
    db.dispose()
    result = upgrade_db(settings)
    assert result.before == "0006" and result.after == head_revision() and result.snapshot is not None
    with sqlite3.connect(result.snapshot / "app.db") as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0006"
    db = Database(settings.db_path)
    with db.session() as s:
        events = audit.list_events(s, audit.AuditFilter(action="app.upgraded"))
        chain = audit.verify_chain(s)
    db.dispose()
    assert len(events) == 1 and chain.ok
    assert json.loads(events[0].details_json) == {
        "from": "0006",
        "to": head_revision(),
        "app_version": "1.0.0",
    }
