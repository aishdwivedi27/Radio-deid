"""SPEC §8 timings on this computer (slow: about 12 minutes, mostly building 2,000 records). TR-PERF-01.

Runs ``tools/bench.py`` at the SPEC sizes: CR 3000 px and MG 4000 px with full-resolution OCR and re-OCR,
a 300-slice CT, the eligibility screen per study, and the release gate with suppression over 2,000
finalised records (the tested limit, D-058). Targets are for a Core i5 / Apple M1 with 16 GB; on a slower
computer a miss here is a finding for docs/PERFORMANCE.md, not something to loosen. Synthetic data only.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import bench

pytestmark = pytest.mark.slow


def test_spec_8_targets(tmp_path: Path) -> None:  # TR-PERF-01, TR-PERF-02
    report = bench.run(bench.parse(["--work", str(tmp_path)]), log=lambda _m: None)
    cases = report["cases"]
    for name in ("cr", "mg", "ct"):
        assert cases[name]["status"] == "awaiting_review", (name, cases[name]["findings"])
    assert cases["ct"]["images"] == 300
    assert cases["gate"]["cohort"]["finalised"] == 2000  # the tested limit (D-058)
    assert cases["gate"]["release"]["state"] == "complete"
    print(bench.table(report))
    assert report["missed"] == [], bench.table(report)
