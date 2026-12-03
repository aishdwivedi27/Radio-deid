"""G10 reads the C7 index once per gate run, not once per record (Phase 7 performance). TR-PERF-01.

Per record it made the gate grow with the square of the record count: 2,000 records took 33.6 s, over the
SPEC §8 target of 30 s; built once, 8.7 s (docs/PERFORMANCE.md, D-058).
"""

from __future__ import annotations

import json

import pytest

from app.services.release import inputs
from app.store.repos import records as recs
from tests.release.conftest import Cohort


def test_c7_index_built_once_for_the_whole_set(cohort: Cohort, monkeypatch: pytest.MonkeyPatch) -> None:
    with cohort.ctx.db.session() as s:
        rows = [
            json.loads(v.row_json)
            for r in recs.finalised_records(s)
            if (v := recs.get_version(s, r.record_id, r.finalised_version or 0)) is not None
        ]
    assert len(rows) == 62
    calls = []
    real = recs.c7_index
    monkeypatch.setattr(recs, "c7_index", lambda s: calls.append(1) or real(s))
    assert inputs.qa_failed(cohort.ctx, rows) == 0
    assert len(calls) == 1


def test_g10_still_catches_a_changed_folder(cohort: Cohort) -> None:  # TR-GATE-10, TR-QA-02
    with cohort.ctx.db.session() as s:
        first = recs.finalised_records(s)[0]
        ver = recs.get_version(s, first.record_id, first.finalised_version or 0)
        assert ver is not None
        row = json.loads(ver.row_json)
    (cohort.ctx.paths.records_dir / row["record_id"] / "record.json").write_text("{}", encoding="utf-8")
    assert inputs.qa_failed(cohort.ctx, [row]) == 1
