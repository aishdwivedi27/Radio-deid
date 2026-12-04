"""Operating-system probes for ``python -m app doctor`` (SPEC §15.4). Each probe runs a fixed command with
fixed arguments (no shell) and returns plain data; ``doctor`` decides PASS/WARN/FAIL. Tests replace the
probe with a fake.

- Windows: ``icacls`` for folder ACLs, ``manage-bde -status`` for BitLocker (needs an administrator
  shell; otherwise the status is unknown).
- macOS: ``diskutil info`` for FileVault / encrypted APFS volumes.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess  # nosec B404 - fixed commands, no shell
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

_TIMEOUT = 20


def _run(cmd: list[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603 - fixed argument list, no shell
            cmd, capture_output=True, text=True, timeout=_TIMEOUT, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return -1, ""
    return done.returncode, (done.stdout or "") + (done.stderr or "")


@dataclass
class HostProbe:
    platform: str = sys.platform

    def acl_principals(self, path: Path) -> list[str] | None:
        """Windows: the principals named in the folder's ACL (``icacls``); None if it cannot be read."""
        code, out = _run(["icacls", str(path)])
        if code != 0:
            return None
        names = []
        for line in out.splitlines():
            text = line.replace(str(path), "", 1).strip()
            if ":" in text and "(" in text:
                names.append(text.split(":", 1)[0].strip())
        return names

    def encryption(self, path: Path) -> bool | None:
        """True if the volume holding ``path`` is encrypted, False if not, None if unknown."""
        if self.platform == "win32":
            drive = path.resolve().drive
            code, out = _run(["manage-bde", "-status", drive])
            if code != 0:
                return None
            low = out.lower()
            if "protection on" in low:
                return True
            if "protection off" in low or "fully decrypted" in low:
                return False
            return None
        if self.platform == "darwin":
            code, out = _run(["diskutil", "info", str(path)])
            if code != 0:
                return None
            for line in out.splitlines():
                key, _, value = line.partition(":")
                if key.strip() in ("FileVault", "Encrypted") and value.strip():
                    return value.strip().lower().startswith("yes")
            return None
        return None

    def port_free(self, port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if os.name != "nt":
                # As uvicorn binds on POSIX: TIME_WAIT left by closed connections (every health probe)
                # must not read as "in use"; a listening socket still refuses the bind. On Windows the flag
                # would allow binding over a live listener, so it stays off (Windows ignores TIME_WAIT here).
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                return False
        return True

    def our_app_on_port(self, port: int) -> bool:
        """True if the process on the port answers like this app: the health body and this app's security
        headers (loopback only)."""
        url = f"http://127.0.0.1:{port}/api/health"
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:  # noqa: S310  # nosec B310 - fixed loopback URL
                body = json.loads(resp.read(4096))
                csp = resp.headers.get("Content-Security-Policy", "")
        except (OSError, ValueError):
            return False
        return body == {"status": "ok"} and "frame-ancestors 'none'" in csp

    def free_gb(self, path: Path) -> float | None:
        import shutil

        try:
            return shutil.disk_usage(path).free / 1e9
        except OSError:
            return None
