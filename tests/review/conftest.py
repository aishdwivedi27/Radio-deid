"""Fixtures for the review tests (Phase 5): the job station from ``tests/jobs`` plus review helpers.
Synthetic data only (SYNTHETIC-DEMO / DEMO-)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.jobs.conftest import Site, live_site, site  # noqa: F401 - fixtures re-exported

__all__ = ["Site", "live_site", "site"]


def start_job(site: Site, folder: Path, role: str = "operator") -> str:  # noqa: F811
    r = site.clients[role].post("/api/jobs/folder", json={"path": str(folder)})
    assert r.status_code == 202, r.text
    site.run()
    return str(r.json()["job_id"])


def pending_ids(site: Site) -> list[str]:  # noqa: F811
    return [p["record_id"] for p in site.clients["reviewer"].get("/api/pending").json()]


def ready_body(
    client: TestClient, record_id: str, category: str = "NORMAL", note: str | None = None
) -> dict[str, Any]:
    """An approve body that satisfies the record's own requirements (views every image if A7-I)."""
    d = client.get(f"/api/pending/{record_id}").json()
    if d["full_view_required"]:
        for img in d["images"]:
            assert client.get(img["full_url"]).status_code == 200
    body: dict[str, Any] = {
        "version": d["version"],
        "finding_category": d["finding_category_prefill"] or category,
        "checks": {c["code"]: True for c in d["required_checks"]},
    }
    if d["note_required"] or note:
        body["note"] = note or "Checked at full size; nothing identifying."
    return body


def approve(client: TestClient, record_id: str, **kw: Any) -> Any:
    return client.post(f"/api/pending/{record_id}/approve", json=ready_body(client, record_id, **kw))


def audit_actions(site: Site) -> list[str]:  # noqa: F811
    rows = site.clients["auditor"].get("/api/audit", params={"limit": 1000}).json()
    items = rows["events"] if isinstance(rows, dict) else rows
    return [e["action"] for e in items]
