#!/usr/bin/env python3
"""Drive INSTALL_GUIDE Part C (C1-C8) over HTTP against a freshly installed, running station (T22).

For the install test on a throwaway station only (synthetic data; invented test passwords). Steps:
C1 the app answers and asks for setup; C2-C4 Admin, Custodian and key; C6 pre-approval banner;
C7 Operator runs a job on ``<app>/reference/sample_inbox``, Reviewer approves every record, the records
list fills; C8 a job on ``<app>/reference/refusal_test`` is refused with the pre-approval notice.
C5 (key backup to USB) is covered by the backup tests; C9 is ``python -m app doctor``.

Prints step results and counts only. Exit 0 when every step passes.

Usage (PowerShell and zsh alike): python tools/install_smoke.py --port 8799 --app <station>/app
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

PASSWORD = "Synthetic-Smoke-2026!"  # noqa: S105  # throwaway station only  # pragma: allowlist secret
NEW_PASSWORD = "Synthetic-Smoke-2027?"  # noqa: S105  # pragma: allowlist secret
NOTICE = "No real patient data may be processed before the ethics approval is recorded."


class Client:
    def __init__(self, base: str) -> None:
        self.base = base
        self.csrf = ""
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def call(self, method: str, path: str, body: Any = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310 - loopback
        req.add_header("Origin", self.base)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.csrf:
            req.add_header("X-CSRF-Token", self.csrf)
        try:
            with self.opener.open(req, timeout=60) as resp:  # nosec B310 - fixed loopback URL
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"FAIL  {method} {path.split('?')[0]} -> HTTP {exc.code}") from None
        return json.loads(raw) if raw else None

    def login(self, username: str, password: str) -> str:
        body = self.call("POST", "/api/auth/login", {"username": username, "password": password})
        if body["stage"] == "password_change":
            self.csrf = body["csrf_token"]
            body = self.call(
                "POST", "/api/auth/password", {"current_password": password, "new_password": NEW_PASSWORD}
            )
            password = NEW_PASSWORD
        self.csrf = body["csrf_token"]
        return password


def ok(step: str, detail: str) -> None:
    print(f"PASS  {step}: {detail}", flush=True)


def check(cond: bool, step: str, detail: str) -> None:
    if not cond:
        raise SystemExit(f"FAIL  {step}: {detail}")
    ok(step, detail)


def wait_job(c: Client, job_id: str, timeout: float = 900) -> dict[str, Any]:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        body: dict[str, Any] = c.call("GET", f"/api/jobs/{job_id}")
        if body["status"] in ("finished", "reconcile_failed", "failed", "cancelled"):
            return body
        time.sleep(2)
    raise SystemExit(f"FAIL  job did not finish in {timeout:.0f} s")


def approve_all(rev: Client) -> int:
    n = 0
    for item in rev.call("GET", "/api/pending"):
        rid = item["record_id"]
        d = rev.call("GET", f"/api/pending/{rid}")
        if d["full_view_required"]:
            for img in d["images"]:
                rev.opener.open(rev.base + img["full_url"], timeout=60).read()  # noqa: S310  # nosec B310
        body: dict[str, Any] = {
            "version": d["version"],
            "finding_category": d["finding_category_prefill"] or "NORMAL",
            "checks": {c["code"]: True for c in d["required_checks"]},
        }
        if d["note_required"]:
            body["note"] = "Install test: checked at full size; synthetic data."
        rev.call("POST", f"/api/pending/{rid}/approve", body)
        n += 1
    return n


def setup(base: str) -> Client:
    c = Client(base)
    st = c.call("GET", "/api/status")
    check(st["setup_required"], "C1 start", "app answers on 127.0.0.1 and shows the setup screen")
    for role in ("admin", "custodian"):
        c.call("POST", f"/api/setup/{role}", {"username": f"smoke-{role}", "password": PASSWORD,
                                              "attest_not_consultant": role == "custodian"})  # fmt: skip
    ok("C2-C3 accounts", "Admin and Custodian created")
    c.call("POST", "/api/setup/key")
    ok("C4 key", "key generated")
    st = c.call("GET", "/api/status")
    check(st["preapproval"] and bool(st["banner"]), "C6 pre-approval", f"banner: {st['banner']}")
    return c


def staff(base: str) -> dict[str, Client]:
    admin = Client(base)
    admin.login("smoke-admin", PASSWORD)
    clients = {}
    for role in ("operator", "reviewer"):
        r = admin.call("POST", "/api/users", {"username": f"smoke-{role}", "roles": [role]})
        clients[role] = Client(base)
        clients[role].login(f"smoke-{role}", r["temporary_password"])
    return clients


def run(base: str, app: Path) -> None:
    setup(base)
    users = staff(base)
    op, rev = users["operator"], users["reviewer"]
    job = op.call("POST", "/api/jobs/folder", {"path": str(app / "reference" / "sample_inbox")})
    body = wait_job(op, job["job_id"])
    counts = body["counts"]
    check(body["notice"] is None and counts["awaiting_review"] > 0, "C7 sample job",
          f"{counts['awaiting_review']} awaiting review, {counts['excluded']} excluded")  # fmt: skip
    approved = approve_all(rev)
    records = rev.call("GET", "/api/records")
    listed = len(records["items"] if isinstance(records, dict) else records)
    check(
        approved > 0 and listed == approved, "C7 review", f"{approved} approved, {listed} in the Records list"
    )
    job = op.call("POST", "/api/jobs/folder", {"path": str(app / "reference" / "refusal_test")})
    body = wait_job(op, job["job_id"])
    check(body["notice"] == NOTICE and body["by_reason"] == {"PRE_APPROVAL_REAL_DATA": 1}, "C8 refusal",
          f"refused with: {body['notice']}")  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="INSTALL_GUIDE C1-C8 against an installed station")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--app", type=Path, required=True, help="the station's app folder")
    args = p.parse_args(argv)
    run(f"http://127.0.0.1:{args.port}", args.app.resolve())
    print("install smoke test: all steps PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
