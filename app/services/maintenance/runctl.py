"""Start and stop the station in the background (SPEC §15.2, §15.3 step 5; INSTALL_GUIDE Part D). TR-INST-01.

The desktop shortcuts (``start.ps1`` / ``stop.ps1`` on Windows, the ``.command`` files on macOS) call
``python -m app start`` and ``python -m app stop``, so the logic is the same on both systems:

- ``start``: refuses if the port is held; otherwise launches ``python -m app serve --background`` as a
  detached process with no console window, waits until ``/api/health`` answers like this app, then opens
  the browser at ``http://127.0.0.1:<port>``. Output goes to ``<data_root>/logs/app.log`` (moved to
  ``app.log.1`` when it passes 10 MB).
- ``serve`` writes ``<data_root>/logs/app.pid`` ("<pid> <port>") and removes it on exit.
- ``stop``: stops the process in the PID file, but only while the port answers like this app (a stale
  PID file is never trusted on its own), then waits for the port to close.
"""

from __future__ import annotations

import os
import signal
import subprocess  # nosec B404 - fixed command, no shell
import sys
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.services.maintenance.host import HostProbe

PID_FILE = "app.pid"
LOG_FILE = "app.log"
LOG_ROTATE_BYTES = 10 * 1024 * 1024
START_TIMEOUT_S = 90.0  # first start loads the OCR and NER models lazily; the server answers before that
STOP_TIMEOUT_S = 15.0


@dataclass(frozen=True)
class RunResult:
    code: int  # 0 ok, 1 failed
    message: str


def pid_path(settings: Settings) -> Path:
    return settings.logs_dir / PID_FILE


def write_pid(settings: Settings) -> Path:
    path = pid_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{os.getpid()} {settings.port}\n", encoding="ascii")
    return path


def remove_pid(settings: Settings) -> None:
    path = pid_path(settings)
    try:
        if path.read_text(encoding="ascii").split()[0] == str(os.getpid()):
            path.unlink()
    except (OSError, IndexError):
        pass


def read_pid(settings: Settings) -> int | None:
    try:
        return int(pid_path(settings).read_text(encoding="ascii").split()[0])
    except (OSError, IndexError, ValueError):
        return None


def _rotate_log(path: Path) -> None:
    if path.is_file() and path.stat().st_size > LOG_ROTATE_BYTES:
        path.replace(path.with_name(LOG_FILE + ".1"))


def _launch(settings: Settings, app_dir: Path) -> subprocess.Popen[bytes]:
    log = settings.logs_dir / LOG_FILE
    log.parent.mkdir(parents=True, exist_ok=True)
    _rotate_log(log)
    flags, new_session = 0, True
    if sys.platform == "win32":
        flags, new_session = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP, False
    with log.open("ab") as out:
        return subprocess.Popen(  # noqa: S603  # nosec B603 - this interpreter, fixed arguments, no shell
            [sys.executable, "-m", "app", "serve", "--background"],
            cwd=app_dir,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            close_fds=True,
            creationflags=flags,
            start_new_session=new_session,
        )


def _wait(check: Callable[[], bool], timeout: float, step: float = 0.5) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(step)
    return check()


def start(
    settings: Settings,
    app_dir: Path,
    probe: HostProbe | None = None,
    open_browser: bool = True,
    timeout: float = START_TIMEOUT_S,
) -> RunResult:
    probe = probe or HostProbe()
    url = f"http://127.0.0.1:{settings.port}"
    if probe.our_app_on_port(settings.port):
        if open_browser:
            webbrowser.open(url)
        return RunResult(0, f"already running at {url}")
    if not probe.port_free(settings.port):
        return RunResult(1, f"port {settings.port} is in use by another program (guide Part G)")
    proc = _launch(settings, app_dir)
    up = _wait(lambda: probe.our_app_on_port(settings.port) or proc.poll() is not None, timeout)
    if not up or proc.poll() is not None:
        return RunResult(1, f"the app did not start; see {settings.logs_dir / LOG_FILE}")
    if open_browser:
        webbrowser.open(url)
    return RunResult(0, f"started at {url}")


def stop(settings: Settings, probe: HostProbe | None = None, timeout: float = STOP_TIMEOUT_S) -> RunResult:
    probe = probe or HostProbe()
    running = probe.our_app_on_port(settings.port)
    pid = read_pid(settings)
    if not running:
        if pid is not None:
            pid_path(settings).unlink(missing_ok=True)  # stale: the process is gone
        return RunResult(0, "not running")
    if pid is None:
        message = f"the app answers on port {settings.port} but {PID_FILE} is missing; restart the PC"
        return RunResult(1, message)
    try:
        os.kill(pid, signal.SIGTERM)  # Windows: TerminateProcess; finalise is crash-safe (reconcile, T20)
    except OSError:
        return RunResult(1, "could not stop the app process; restart the PC")
    if not _wait(lambda: probe.port_free(settings.port), timeout):
        return RunResult(1, "the app did not stop in time; restart the PC")
    pid_path(settings).unlink(missing_ok=True)
    return RunResult(0, "stopped")
