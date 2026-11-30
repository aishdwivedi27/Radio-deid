"""Security review (Phase 7, SPEC §7): no debug surface, no default credentials, no stack traces in HTTP
responses. TR-SEC-01, TR-SEC-02."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.store.models.auth import User
from tests.api.conftest import BASE, Station

PLANTED = "Ramesh Kumar UHID-778812 /Users/Shared/DeidData/inbox/secret.dcm"


def _boom() -> None:
    raise RuntimeError(PLANTED)


def test_unexpected_error_has_fixed_body_and_no_traceback(station: Station) -> None:
    station.app.add_api_route("/api/_boom", _boom, methods=["GET"])
    client = TestClient(station.app, base_url=BASE, raise_server_exceptions=False)
    r = client.get("/api/_boom")
    assert r.status_code == 500
    assert r.json() == {
        "error": "internal",
        "message": "Something went wrong. The error was logged without patient data.",
    }
    for needle in ("Traceback", "RuntimeError", "Ramesh", "UHID", "/Users/", 'File "'):
        assert needle not in r.text


def test_no_debug_or_docs_routes(station: Station) -> None:
    assert station.app.debug is False
    for path in ("/docs", "/redoc", "/openapi.json", "/api/docs", "/api/openapi.json"):
        r = station.client.get(path)
        assert r.status_code in (404, 405) or "openapi" not in r.text.lower(), path


def test_session_cookie_flags(station: Station) -> None:  # SPEC §7 Sessions
    r = station.client.post(
        "/api/auth/login", json={"username": "admin1", "password": station.passwords["admin1"]}
    )
    assert r.status_code == 200, r.text
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie
    assert station.passwords["admin1"].lower() not in cookie


def test_no_default_users_before_setup(fresh: Station) -> None:
    with fresh.ctx.db.session() as s:
        assert s.query(User).count() == 0
    for name, password in (("admin", "admin"), ("admin", "password"), ("custodian", "custodian")):
        r = fresh.client.post("/api/auth/login", json={"username": name, "password": password})
        assert r.status_code in (401, 503), (name, r.status_code)
