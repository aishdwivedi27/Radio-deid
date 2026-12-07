"""CSV and markdown for the EC annual report (SPEC §14). TR-ECR-01.

``Row`` is one fact: a ``section`` plus the columns it uses (the rest stay blank). Breach rows carry dates
and coded values only, never the description or statutory notes.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Any

from app.store.models.governance import EthicsApproval
from app.store.models.release import Breach

Row = dict[str, Any]
COLUMNS = (
    "section", "category", "ref_id", "related_id", "licensee_id", "channel", "modality", "date",
    "count", "records", "images", "detail",
)  # fmt: skip
SECTIONS = (
    ("releases", "Releases"),
    ("suppression", "Small-group suppression"),
    ("exclusions", "Exclusions by reason"),
    ("withdrawals", "Withdrawals"),
    ("withdrawn_held_by_licensee", "Licensees holding withdrawn records"),
    ("consents", "Consents recorded"),
    ("list_versions", "Patient list versions"),
    ("reid_tests", "Re-identification tests"),
    ("breaches", "Breaches"),
    ("allowlist_rules", "Allowlist and rule changes"),
    ("key_events", "Key events (backup, rotation)"),
)
EC_NOTICE_HOURS = 72


def amendment_refs(a: EthicsApproval | None) -> list[str]:
    return sorted(json.loads(a.ec_amendment_refs_json or "[]")) if a is not None else []


def _hours(start: str, end: str | None) -> float | None:
    if not end:
        return None
    try:
        delta = dt.datetime.fromisoformat(end) - dt.datetime.fromisoformat(start)
    except ValueError:
        return None
    return round(delta.total_seconds() / 3600, 1)


def breach_row(b: Breach) -> Row:
    affected = json.loads(b.affected_json or "{}")
    hours = _hours(b.discovered_at, b.ec_notified_at)
    within = "" if hours is None else ("yes" if hours <= EC_NOTICE_HOURS else "no")
    detail = ";".join(
        [
            f"ec_notified={(b.ec_notified_at or '')[:10]}",
            f"hours_to_ec={'' if hours is None else hours}",
            f"within_72h={within}",
            f"closed={(b.closed_at or '')[:10]}",
            f"releases_paused={'yes' if b.releases_paused else 'no'}",
        ]
    )
    return {
        "section": "breaches",
        "category": "closed" if b.closed_at else "open",
        "ref_id": f"BR-{b.id}",
        "date": b.discovered_at[:10],
        "count": len(affected.get("release_ids") or []),
        "records": len(affected.get("licensee_ids") or []),
        "detail": detail,
    }


def _ordered(rows: Iterable[Row]) -> list[Row]:
    order = {name: i for i, (name, _) in enumerate(SECTIONS)}
    return sorted(rows, key=lambda r: order[r["section"]])


def to_csv(head: dict[str, Any], rows: Sequence[Row]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n", restval="")
    w.writeheader()
    for key in ("from", "to", "generated_at", "app_version", "ethics_approval_ref", "approval_date",
                "protocol_version"):  # fmt: skip
        w.writerow({"section": "report", "category": key, "ref_id": str(head[key])})
    for r in _ordered(rows):
        w.writerow({k: r.get(k, "") for k in COLUMNS})
    return buf.getvalue()


def _table(headers: Sequence[str], body: Iterable[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in body]
    return lines if len(lines) > 2 else ["None in this period."]


def _sum(rows: Iterable[Row], key: str) -> list[list[Any]]:
    """Release totals by one column: [value, releases, records, images]. By modality the records and images
    in that modality are added; otherwise each release counts once with its own totals."""
    acc: dict[str, list[Any]] = defaultdict(lambda: [set(), 0, 0])
    for r in rows:
        a = acc[str(r.get(key) or "-")]
        if key != "modality" and r["ref_id"] in a[0]:
            continue
        a[0].add(r["ref_id"])
        a[1] += int((r.get("records") if key == "modality" else r.get("_records", r.get("records"))) or 0)
        a[2] += int((r.get("images") if key == "modality" else r.get("_images", r.get("images"))) or 0)
    return [[k, len(v[0]), v[1], v[2]] for k, v in sorted(acc.items())]


def _section(name: str, rows: list[Row]) -> list[str]:
    if name == "releases":
        out = ["By licensee:", ""] + _table(
            ["Licensee", "Releases", "Records", "Images"], _sum(rows, "licensee_id")
        )
        out += ["", "By channel:", ""] + _table(
            ["Channel", "Releases", "Records", "Images"], _sum(rows, "channel")
        )
        out += ["", "By modality:", ""] + _table(
            ["Modality", "Releases", "Records", "Images"], _sum(rows, "modality")
        )
        return out
    cols = [c for c in COLUMNS[1:] if any(r.get(c) not in (None, "") for r in rows)]
    return _table(cols, ([r.get(c, "") for c in cols] for r in rows))


def _approval_line(head: dict[str, Any]) -> str:
    ref = head["ethics_approval_ref"]
    if not ref:
        return "- Ethics approval: none recorded"
    if head.get("approval_attested"):  # CR-02
        return (
            f"- Ethics approval: {ref}, approved {head.get('approval_date') or '-'}; attested by the "
            "Custodian, letter held on file at the centre"
        )
    return (
        f"- Ethics approval: {ref}, protocol {head['protocol_version'] or '-'}, "
        f"expires {head['approval_expiry'] or '-'}"
    )


def to_markdown(head: dict[str, Any], rows: Sequence[Row]) -> str:
    by: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        by[r["section"]].append(r)
    lines = [
        "# EC annual report",
        "",
        f"- Period: {head['from']} to {head['to']} (inclusive)",
        f"- Generated: {head['generated_at']} (app {head['app_version']})",
        _approval_line(head),
        "- Data are pseudonymised (the centre keeps the key). This report holds IDs, dates and counts only.",
    ]
    for name, title in SECTIONS:
        lines += ["", f"## {title}", ""] + _section(name, by.get(name, []))
    return "\n".join(lines) + "\n"
