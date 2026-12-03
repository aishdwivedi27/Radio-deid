"""A record withdrawn for a defect leaves every later release (G7; INCIDENT_RUNBOOK Step 4; D-061).
TR-WDR-03.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.services.auth import access
from app.services.governance import breaches
from app.services.records import withdraw_defect
from app.services.release.create import create_release
from app.services.release.inputs import ReleaseRequest
from app.store.models.release import ReleaseRecord
from tests.release.conftest import CUSTODIAN, REVIEWER, Cohort


def test_next_release_leaves_out_a_defect_withdrawal(cohort: Cohort, monkeypatch: pytest.MonkeyPatch) -> None:
    def release() -> tuple[set[str], int]:
        req = ReleaseRequest(export_type="release", licensee_id="LAB-01")
        out = create_release(cohort.ctx, REVIEWER, req)
        with cohort.ctx.db.session() as s:
            q = s.query(ReleaseRecord.record_id)
            rows = q.filter(ReleaseRecord.release_id == out["release_id"]).all()
        return {r[0] for r in rows}, out["manifest"]["withdrawn_excluded_count"]

    first, withdrawn_before = release()
    rid = sorted(first)[0]  # a record that was released, not one withheld by suppression
    at = dt.datetime.now().astimezone() - dt.timedelta(hours=1)
    opened = breaches.open_breach(cohort.ctx, CUSTODIAN, breaches.BreachInput(at, "Synthetic drill: defect"))
    monkeypatch.setattr(access, "confirm_password", lambda *_a, **_k: None)  # no user rows in this cohort
    withdraw_defect.withdraw_for_defect(cohort.ctx, CUSTODIAN, rid, int(opened["id"]), "x")
    second, withdrawn_after = release()
    assert rid not in second and second < first
    assert withdrawn_after == withdrawn_before + 1
