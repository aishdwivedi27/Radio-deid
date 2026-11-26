"""Records list over the API: filters, ``q`` and pages of 50 (SPEC §5.4). TR-REV-01 (records side), TR-WDR-03.

Rows come from ``query.list_records`` (latest finalised version per record, withdrawn hidden unless asked
for), so the list and the release candidates never disagree. Newest finalisation first; ties by record_id.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.auth.errors import Actor, bad_request
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.records.query import RecordFilters, list_records

PAGE_SIZE = 50


@dataclass(frozen=True)
class Page:
    items: list[dict[str, Any]]
    page: int
    total: int

    def as_dict(self) -> dict[str, Any]:
        pages = max(1, -(-self.total // PAGE_SIZE))
        return {
            "items": self.items,
            "page": self.page,
            "per_page": PAGE_SIZE,
            "total": self.total,
            "pages": pages,
        }


def _q_match(item: dict[str, Any], q: str) -> bool:
    """``q`` is a prefix of a record_id or a patient_code (both are pseudonyms; case-insensitive)."""
    q = q.strip().upper()
    return any(str(item[k]).upper().startswith(q) for k in ("record_id", "patient_code"))


def browse(
    ctx: ServiceContext, actor: Actor, filters: RecordFilters, q: str | None = None, page: int = 1
) -> dict[str, Any]:
    access.check(ctx, actor, "records.view", "records.list")
    if page < 1:
        raise bad_request("page starts at 1.")
    if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
        raise bad_request("from is after to.")
    items = list_records(ctx, filters)
    if q:
        items = [i for i in items if _q_match(i, q)]
    items.sort(key=lambda i: (i["finalised_at"] or "", i["record_id"]), reverse=True)
    start = (page - 1) * PAGE_SIZE
    return Page(items[start : start + PAGE_SIZE], page, len(items)).as_dict()
