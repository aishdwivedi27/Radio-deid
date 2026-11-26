"""Re-identification test results (SPEC §13.7). TR-REID-02, TR-REID-03.

The Custodian records tester, date, method, cases attempted, cases re-identified and notes. Pass or fail is
derived, never typed: pass means 0 re-identified. For gate G6 a modality counts as passed only while its
**latest** test passed, so a fail blocks that modality until a new test passes after remediation.
Audited ``reid.recorded`` (modality, result, counts; no free text).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.auth.errors import Actor, AppError, not_found
from app.services.auth import access
from app.services.context import ServiceContext, now_iso
from app.store import audit
from app.store.models.release import ReidTest
from app.store.repos import registers as reg

MODALITY = re.compile(r"^[A-Z]{2}$")
READERS = ("reid.record", "releases.create")


@dataclass(frozen=True)
class ReidInput:
    modality: str
    tester: str
    tested_on: dt.date
    method: str
    cases_attempted: int
    cases_reidentified: int
    notes: str = ""
    release_id: str | None = None  # the reid_sample release that was tested, if any


def _invalid(message: str) -> AppError:
    return AppError(422, "reid_invalid", message)


def _validate(i: ReidInput) -> None:
    if not MODALITY.match(i.modality or ""):
        raise _invalid("modality is a two-letter DICOM modality code (e.g. CT, MR, CR).")
    if not i.tester.strip() or len(i.tester) > 200 or not i.method.strip():
        raise _invalid("tester and method are required.")
    if i.cases_attempted < 1 or not 0 <= i.cases_reidentified <= i.cases_attempted:
        raise _invalid("cases_attempted must be at least 1 and cases_reidentified between 0 and it.")
    if i.tested_on > dt.date.today():
        raise _invalid("tested_on is in the future.")


def _view(t: ReidTest) -> dict[str, Any]:
    keys = ("id", "modality", "release_id", "tester", "tested_on", "method", "cases_attempted")
    out = {k: getattr(t, k) for k in keys}
    out.update(
        cases_reidentified=t.cases_reidentified,
        result="pass" if t.passed else "fail",
        notes=t.notes,
        recorded_by=t.recorded_by,
        recorded_at=t.recorded_at,
    )
    return out


def latest_by_modality(s: Session) -> dict[str, ReidTest]:
    latest: dict[str, ReidTest] = {}
    for t in reg.reid_tests(s):  # ordered by tested_on, id: the last one wins
        latest[t.modality] = t
    return latest


def passed_modalities(s: Session) -> set[str]:
    """Modalities whose latest re-identification test passed (gate G6)."""
    return {m for m, t in latest_by_modality(s).items() if t.passed}


def list_tests(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    access.check_any(ctx, actor, READERS, "reid_tests.list")
    with ctx.db.session() as s:
        items = [_view(t) for t in reg.reid_tests(s)]
        status = {
            m: {"result": "pass" if t.passed else "fail", "test_id": t.id, "tested_on": t.tested_on}
            for m, t in sorted(latest_by_modality(s).items())
        }
    return {"items": items, "by_modality": status}


def record_test(ctx: ServiceContext, actor: Actor, data: ReidInput) -> dict[str, Any]:
    access.check(ctx, actor, "reid.record", "reid_tests.record")
    _validate(data)
    passed = data.cases_reidentified == 0
    with ctx.db.transaction() as s:
        if data.release_id is not None:
            release = reg.get_release(s, data.release_id)
            if release is None or release.export_type != "reid_sample":
                raise not_found("No such re-identification sample release.")
        row = reg.add_reid_test(
            s,
            {
                "modality": data.modality,
                "release_id": data.release_id,
                "tester": data.tester.strip(),
                "tested_on": data.tested_on.isoformat(),
                "method": data.method.strip(),
                "cases_attempted": data.cases_attempted,
                "cases_reidentified": data.cases_reidentified,
                "passed": passed,
                "notes": data.notes,
                "recorded_by": actor.user_id,
                "recorded_at": now_iso(),
            },
        )
        details = {
            "modality": data.modality,
            "result": "pass" if passed else "fail",
            "attempted": data.cases_attempted,
            "reidentified": data.cases_reidentified,
        }
        audit.append_event(s, "reid.recorded", "reid_test", str(row.id), details, actor.user_id)
        return _view(row)
