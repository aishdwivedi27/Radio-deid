"""``tools/bench.py`` smoke test on tiny inputs (the full SPEC §8 run is in docs/PERFORMANCE.md). TR-PERF-01.

Checks the bench runs every case, times the release gate apart from packaging, and prints timings and
counts only: no planted patient value appears in its report or output.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools import bench, bench_cases

PLANTED = [
    "Iyer",
    "Lakshmi",
    "LAKSHMI",
    "UHID-55012345",
    "19710214",
    "14/02/1971",
    "9840012345",
    "Gandhi Road",
    "Menon",
    "ACC-BENCH",
    "SUNRISE",
    "DEMO-BX",
    "Rao^Kiran",
]


def test_bench_small_run_reports_timings_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_json = tmp_path / "bench.json"
    argv = ["--work", str(tmp_path / "w"), "--only", "ct,screen,gate", "--ct-slices", "2"]
    code = bench.main([*argv, "--records", "12", "--json", str(out_json)])
    assert code == 0
    report = json.loads(out_json.read_text(encoding="utf-8"))
    cases = report["cases"]
    assert set(cases) == {"ocr_load", "ct", "screen", "gate"}
    assert cases["ct"]["images"] == 2 and cases["ct"]["status"] == "awaiting_review"
    assert cases["ct"]["ocr_calls"] == 0  # CT is not OCR'd (SPEC §6.1)
    gate = cases["gate"]
    assert gate["cohort"]["finalised"] == 12
    assert gate["catalogue"]["state"] == "complete"
    assert gate["release"]["state"] in ("complete", "refused")  # 12 records: groups below k are refused (G8)
    assert set(gate["release"]["steps_s"]) == {"apply_withdrawals", "select", "gate_input", "qa_failed"}
    assert set(report["machine"]) == {"os", "cpu", "logical_cpus", "ram_gb", "python"}
    printed = capsys.readouterr().out + out_json.read_text(encoding="utf-8")
    assert "gate" in printed and "ct" in printed
    for value in PLANTED:
        assert value not in printed, value


def test_reuse_cohort_skips_the_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "w" / "cohort_12"
    root.mkdir(parents=True)
    (root / "COHORT_DONE").write_text("12 12\n", encoding="utf-8")
    calls: list[Any] = []
    monkeypatch.setattr(bench_cases, "build_cohort", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(bench, "_one_export", lambda *a, **k: {"gate_s": 0.1})
    out = bench.case_gate(tmp_path / "w", bytes(32), 12, True, lambda _m: None)
    assert calls == [] and out["cohort"] == "reused" and out["seconds"] == 0.1


def test_strict_exit_code_on_a_missed_target(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = {"machine": {}, "cases": {"cr": {"seconds": 12.0, "target_s": 10.0}}, "missed": ["cr"]}
    monkeypatch.setattr(bench, "run", lambda _a: fake)
    assert bench.main(["--strict"]) == 1
    assert bench.main([]) == 0
    assert "MISS" in bench.table(fake)
