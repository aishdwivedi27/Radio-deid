"""The app never opens an outbound connection at runtime (SPEC §7, §8 Offline; CLAUDE.md rule 15). TR-SEC-01.

Every socket connect and name lookup to a non-loopback address is refused and recorded while the sample
inbox runs end to end with OCR and NER on (the libraries most likely to fetch something: RapidOCR, spaCy,
Presidio and its tldextract dependency). Synthetic data only.
"""

from __future__ import annotations

import ipaddress
import socket
from pathlib import Path
from typing import Any

import pytest

from app.services.jobs import run
from tests.jobs.conftest import Site, folder_files, upload

_LOOPBACK_NAMES = {"localhost", "127.0.0.1", "::1", "testserver"}


def _is_loopback(host: Any) -> bool:
    if host is None:
        return True
    text = host.decode() if isinstance(host, bytes) else str(host)
    if text in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(text).is_loopback
    except ValueError:
        return False


def test_sample_job_makes_no_outbound_connection(
    site: Site, sample_inbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[str] = []
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def connect(self: socket.socket, address: Any) -> Any:
        host = address[0] if isinstance(address, tuple) else None
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_loopback(host):
            attempts.append(f"connect {host}")
            raise OSError("outbound connection blocked by test")
        return real_connect(self, address)

    def connect_ex(self: socket.socket, address: Any) -> Any:
        host = address[0] if isinstance(address, tuple) else None
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_loopback(host):
            attempts.append(f"connect_ex {host}")
            return 111
        return real_connect_ex(self, address)

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if not _is_loopback(host):
            attempts.append(f"getaddrinfo {host}")
            raise socket.gaierror("name lookup blocked by test")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    with pytest.raises(OSError):  # the guard itself works (TEST-NET-1 address, never routed)
        socket.create_connection(("192.0.2.1", 80), timeout=1)
    assert attempts == ["connect 192.0.2.1"] or attempts == ["getaddrinfo 192.0.2.1"]
    attempts.clear()
    monkeypatch.setattr(run, "OCR_ENABLED", True)
    monkeypatch.setattr(run, "NER_ENABLED", True)

    op = site.clients["operator"]
    r = upload(op, folder_files(sample_inbox))
    assert r.status_code == 202, r.text
    assert site.run() == 1
    job = op.get(f"/api/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "finished", job
    assert attempts == []
