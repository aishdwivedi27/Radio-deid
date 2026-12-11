"""Run a throwaway station from the repository (VS Code terminal).

Every run starts empty: a new data folder in the system temp folder, so the first-run setup (users),
the ethics approval and a new centre key are needed each time. When the server stops (Ctrl+C), the
whole folder is deleted: database, key, users, staging, output and logs. A folder left by a run that
was killed (terminal closed) is deleted at the next start.

Input folders are read only (never deleted): the repository's ``reference`` folder (synthetic
samples), the station inbox when it exists, and any ``--input`` folder.

    python tools/dev_session.py [--port 8765] [--input FOLDER ...]

Pseudonym IDs differ between runs, because each run has its own key.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SESSION_NAME = "deid-dev-session"
STATION_INBOXES = (Path("D:/DeidData/inbox"), Path("/Users/Shared/DeidData/inbox"))


def session_root(base: Path | None = None) -> Path:
    """The single throwaway folder, outside the repository so nothing can reach git."""
    return (base or Path(tempfile.gettempdir())) / SESSION_NAME


def input_roots(extra: list[str], station_inboxes: tuple[Path, ...] = STATION_INBOXES) -> list[Path]:
    roots = [REPO / "reference"] + [p for p in station_inboxes if p.is_dir()]
    roots += [Path(p).expanduser().resolve() for p in extra]
    return list(dict.fromkeys(roots))


def destroy(root: Path, tries: int = 10) -> bool:
    """Delete the session folder; retry while Windows still holds the database file."""
    for _ in range(tries):
        if not root.exists():
            return True
        shutil.rmtree(root, ignore_errors=True)
        if not root.exists():
            return True
        time.sleep(0.5)
    return not root.exists()


def session_env(root: Path, port: int, roots: list[Path]) -> dict[str, str]:
    return dict(
        os.environ,
        DEID_SETTINGS=str(root / "none.toml"),  # never the repository's or the station's settings.toml
        DEID_DATA_ROOT=str(root / "data"),
        DEID_INPUT_ROOTS=os.pathsep.join(str(r) for r in roots),
        DEID_PORT=str(port),
        DEID_VIEWER_PORT=str(port + 1),
    )


def run_server(env: dict[str, str]) -> int:
    """Serve in the foreground; on Ctrl+C let the server shut down before the folder is deleted."""
    proc = subprocess.Popen([sys.executable, "-m", "app", "serve"], cwd=REPO, env=env)
    try:
        return proc.wait()
    except KeyboardInterrupt:
        try:
            return proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            return proc.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--input", action="append", default=[], help="extra read-only input folder")
    args = parser.parse_args(argv)
    root = session_root()
    if not destroy(root):
        print(f"Cannot delete the old session folder {root}: is another session running?")
        return 1
    root.mkdir(parents=True)
    roots = input_roots(args.input)
    print(f"Throwaway session at http://127.0.0.1:{args.port} (deleted when stopped)")
    print("Input folders: " + ", ".join(str(r) for r in roots))
    try:
        code = run_server(session_env(root, args.port, roots))
    finally:
        gone = destroy(root)
        print("Session data deleted." if gone else f"Could not delete {root}: delete it by hand.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
