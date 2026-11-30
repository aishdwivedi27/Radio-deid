"""Dependency audit of the pinned locks (Phase 7 security review). Needs the internet, so it runs only in
``check_all -Release`` and CI, never at app runtime.

On Windows, TLS inspection by antivirus or a proxy can put a root certificate in the Windows store that
certifi does not know. The CA bundle passed to pip-audit is certifi plus the Windows ROOT and CA stores.

Usage: python tools/run_pip_audit.py [lock ...]   (default: requirements.lock requirements-dev.lock)
"""

from __future__ import annotations

import os
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCKS = ("requirements.lock", "requirements-dev.lock")


def _ca_bundle() -> str:
    import certifi

    pem = Path(certifi.where()).read_text(encoding="ascii")
    if sys.platform == "win32":
        for store in ("ROOT", "CA"):
            for der, encoding, _trust in ssl.enum_certificates(store):  # type: ignore[attr-defined,unused-ignore]
                if encoding == "x509_asn":
                    pem += ssl.DER_cert_to_PEM_cert(der)
    fd, path = tempfile.mkstemp(suffix=".pem")
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        fh.write(pem)
    return path


def main(argv: list[str]) -> int:
    locks = argv or list(DEFAULT_LOCKS)
    bundle = _ca_bundle()
    env = {**os.environ, "REQUESTS_CA_BUNDLE": bundle}
    failed = 0
    try:
        for lock in locks:
            print(f"pip-audit {lock}")
            cmd = [
                sys.executable,
                "-m",
                "pip_audit",
                "-r",
                str(ROOT / lock),
                "--require-hashes",
                "--disable-pip",
            ]
            failed += subprocess.run(cmd, env=env, check=False).returncode != 0
    finally:
        os.unlink(bundle)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
