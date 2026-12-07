"""EC annual report for a date range (SPEC §14). TR-ECR-01.

Custodian and Auditor (``audit.view``). The report is a zip with ``ec_annual.csv`` (one table, one row per
fact) and ``ec_annual.md`` (the same facts as a summary). It holds IDs, codes, dates and counts only:
licensee IDs (not legal names), REID/BR numbers (not tester names, breach descriptions or notes), and
the ethics approval reference and protocol version (not the committee name, which may name the
institution). Each export is audited ``export.created`` with type ``ec_report``.
"""

from __future__ import annotations

import datetime as dt
import io
import zipfile
from typing import Any

from app import __version__
from app.auth.errors import Actor, AppError
from app.deid import version as pipeline
from app.deid.schemas import allowlist, load_exclusion_rules
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.services.reports import ec_render
from app.services.reports.ec_render import Row
from app.store import audit
from app.store.repos import ec_report as repo
from app.store.repos import governance as gov

KEY_ACTIONS = ("key.created", "key.backed_up", "key.rotated", "key.backup_requested", "key.rotate_requested")
MAX_DAYS = 3660  # ten years


def default_range(today: dt.date | None = None) -> tuple[dt.date, dt.date]:
    """The twelve months ending today."""
    end = today or dt.date.today()
    try:
        start = end.replace(year=end.year - 1) + dt.timedelta(days=1)
    except ValueError:  # 29 February
        start = end.replace(year=end.year - 1, day=28) + dt.timedelta(days=1)
    return start, end


def _releases(s: Any, lo: str, hi: str) -> list[Row]:
    rows: list[Row] = []
    for r in repo.releases(s, lo, hi):
        base = {
            "ref_id": r["release_id"],
            "licensee_id": r["licensee_id"],
            "channel": r["channel"],
            "category": r["export_type"],
            "date": r["created_at"][:10],
        }
        for mod, c in sorted(r["by_modality"].items()) or [("", {})]:
            rows.append(
                {
                    **base,
                    "section": "releases",
                    "modality": mod,
                    "count": 1,
                    "records": c.get("records", r["records"]),
                    "images": c.get("images", r["images"]),
                    "_records": r["records"],
                    "_images": r["images"],
                }
            )
        rows.append(
            {
                **base,
                "section": "suppression",
                "count": r["suppressed"],
                "detail": f"withdrawn_excluded={r['withdrawn_excluded']}",
            }
        )
    return rows


def _withdrawals(s: Any, lo: str, hi: str) -> list[Row]:
    rows: list[Row] = [
        {"section": "withdrawals", "category": reason, "count": n}
        for reason, n in repo.withdrawals(s, lo, hi)
    ]
    for h in repo.licensees_holding_withdrawn(s, lo, hi):
        rows.append(
            {
                "section": "withdrawn_held_by_licensee",
                "licensee_id": h["licensee_id"],
                "count": h["releases"],
                "records": h["records"],
                "date": h["deletion_certificate_date"],
                "detail": "deletion_certificate"
                if h["deletion_certificate_date"]
                else "no_deletion_certificate",
            }
        )
    return rows


def _registers(s: Any, lo: str, hi: str) -> list[Row]:
    rows: list[Row] = [
        {"section": "exclusions", "category": reason, "ref_id": rule, "count": n}
        for reason, rule, n in repo.exclusions(s, lo, hi)
    ]
    rows += [{"section": "consents", "category": v, "count": n} for v, n in repo.consents(s, lo, hi).items()]
    rows += [
        {
            "section": "list_versions",
            "category": lv.list_type,
            "ref_id": str(lv.id),
            "date": lv.imported_at[:10],
            "count": lv.rows,
            "records": lv.matched,
        }
        for lv in repo.list_versions(s, lo, hi)
    ]
    rows += [
        {
            "section": "reid_tests",
            "ref_id": f"REID-{t.id}",
            "related_id": t.release_id or "",
            "modality": t.modality,
            "date": t.tested_on,
            "category": "pass" if t.passed else "fail",
            "count": t.cases_attempted,
            "records": t.cases_reidentified,
        }
        for t in repo.reid_tests(s, lo, hi)
    ]
    rows += [ec_render.breach_row(b) for b in repo.breaches(s, lo, hi)]
    return rows


def _changes(s: Any, lo: str, hi: str) -> list[Row]:
    rows: list[Row] = [
        {
            "section": "allowlist_rules",
            "category": "current",
            "ref_id": f"allowlist={allowlist().version}",
            "related_id": f"rules={load_exclusion_rules()['rules_version']}",
            "detail": f"pipeline={pipeline.PIPELINE_VERSION}",
        },
    ]
    rows += [
        {
            "section": "allowlist_rules",
            "category": "in_use",
            "ref_id": f"pipeline={v['pipeline_version']}",
            "related_id": f"rules={v['rules_version']}",
            "date": v["first"],
            "records": v["records"],
            "detail": f"last={v['last']}",
        }
        for v in repo.versions_in_use(s, lo, hi)
    ]
    a = gov.active_approval(s)
    for ref in ec_render.amendment_refs(a):
        rows.append({"section": "allowlist_rules", "category": "ec_amendment_ref", "ref_id": ref})
    for ev in repo.events(s, KEY_ACTIONS, lo, hi):
        rows.append(
            {
                "section": "key_events",
                "category": ev.action,
                "ref_id": ev.target_id,
                "date": ev.ts[:10],
                "count": 1,
            }
        )
    return rows


def collect(ctx: ServiceContext, start: dt.date, end: dt.date) -> tuple[dict[str, Any], list[Row]]:
    lo, hi = start.isoformat(), (end + dt.timedelta(days=1)).isoformat()
    with ctx.db.session() as s:
        a = gov.active_approval(s)
        head = {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "generated_at": now_iso(),
            "app_version": __version__,
            "ethics_approval_ref": a.approval_ref if a else "",
            "approval_date": a.approval_date if a else "",
            "approval_attested": bool(a and a.attested),  # CR-02: the letter is held on file as a hard copy
            "protocol_version": (a.protocol_version or "") if a else "",
            "approval_expiry": (a.expiry_date or "") if a else "",
        }
        rows = _releases(s, lo, hi) + _withdrawals(s, lo, hi) + _registers(s, lo, hi) + _changes(s, lo, hi)
    return head, rows


def build_zip(ctx: ServiceContext, actor: Actor, start: dt.date, end: dt.date) -> tuple[str, bytes]:
    """Audit first, then return ``(file name, zip bytes)``."""
    access.check(ctx, actor, "audit.view", "reports.ec_annual")
    if start > end:
        raise AppError(422, "invalid_range", "'from' is after 'to'.")
    if (end - start).days > MAX_DAYS:
        raise AppError(422, "invalid_range", "The range is longer than ten years.")
    span = f"{start.isoformat()}_{end.isoformat()}"
    with ctx.db.transaction() as s:
        details = {"type": "ec_report", "from": start.isoformat(), "to": end.isoformat()}
        audit.append_event(s, "export.created", "ec_report", span, details, actor.user_id)
    head, rows = collect(ctx, start, end)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ec_annual.csv", ec_render.to_csv(head, rows))
        z.writestr("ec_annual.md", ec_render.to_markdown(head, rows))
    return f"ec_annual_{span}.zip", buf.getvalue()
