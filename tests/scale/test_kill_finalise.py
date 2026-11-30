"""Kill the process at random points during finalise, 20 times (Phase 7; CLAUDE.md rule 5; SPEC §5.3 step 7;
D-019). TR-REL-NF-01. Marker ``slow``: run by ``check_all -Release``.

For each of 20 approved records, a child process runs ``finalise`` under a line tracer that calls
``os._exit(9)`` at the k-th line executed inside ``app/`` (k drawn with a fixed seed from 1 to the line
count of one full finalise, measured first). Nothing is cleaned up and nothing is rolled back. The parent
then "restarts": it runs ``reconcile`` (no mismatches allowed), checks ``assert_outputs_consistent``, and
finalises again where the kill came before the database commit. At the end every record has exactly one
row in ``records.jsonl``/``.csv`` and one row per image in ``images.jsonl``/``.csv``: none missing, none
twice.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

from app.services.records.approve import record_decision
from app.services.records.finalise import finalise
from app.services.records.reconcile import reconcile
from tests.deid.helpers import write_study
from tests.helpers.outputs import assert_outputs_consistent
from tests.services.conftest import CATEGORY, REVIEWER, csv_rows, ingest_folder, lines, make_ctx

pytestmark = pytest.mark.slow
REPO = Path(__file__).resolve().parents[2]
KILLS = 20
SEED = 20261130
IMAGES = 3

CHILD = """
import os, sys
from pathlib import Path
from app.services.context import ServiceContext
from app.services.records.finalise import finalise
root, rid, version, kill_at = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
app_dir = str(Path.cwd() / "app")
seen = 0
def tracer(frame, event, arg):
    global seen
    if not frame.f_code.co_filename.startswith(app_dir):
        return None
    if event == "line":
        seen += 1
        if seen == kill_at:
            os._exit(9)  # the process dies here: no cleanup, no rollback, no finally
    return tracer
ctx = ServiceContext.open(root / "output", root / "app_data")
sys.settrace(tracer)
status = finalise(ctx, rid, version, "u_0003", "NORMAL").status
sys.settrace(None)
print(f"lines={seen} status={status}")
"""


def _pending(root: Path, key: bytes, n: int) -> list[tuple[str, int]]:
    ctx = make_ctx(root)
    try:
        out = []
        for i in range(n):
            folder = root / "in" / f"s{i:02d}"
            write_study(folder, IMAGES, modality="CT", patient_id=f"DEMO-KILL-{i:02d}")
            [res] = [r for r in ingest_folder(ctx, folder, key) if r.status == "awaiting_review"]
            record_decision(ctx, res.record_id, res.version or 0, REVIEWER, "approved", CATEGORY)
            out.append((res.record_id, res.version or 0))
        return out
    finally:
        ctx.db.dispose()


def _child(root: Path, rid: str, version: int, kill_at: int) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    args = [sys.executable, "-c", CHILD, str(root), rid, str(version), str(kill_at)]
    return subprocess.run(args, env=env, cwd=REPO, capture_output=True, text=True, check=False, timeout=300)


def _restart(root: Path, rid: str, version: int) -> str:
    """What the next start of the app does: reconcile, then the reviewer's approval is finalised."""
    ctx = make_ctx(root)
    try:
        report = reconcile(ctx)
        assert report.mismatches == [], report
        assert_outputs_consistent(ctx.paths.output_root, ctx)
        status = finalise(ctx, rid, version, REVIEWER, CATEGORY).status
        assert status in ("finalised", "already_finalised"), status
        assert reconcile(ctx).changed is False
        return status
    finally:
        ctx.db.dispose()


def test_kill_during_finalise_20_times(tmp_path: Path, key: bytes) -> None:
    records = _pending(tmp_path, key, KILLS + 1)
    calibrate = _child(tmp_path, *records[0], kill_at=0)  # one full finalise: count its lines
    assert calibrate.returncode == 0, calibrate.stderr[-2000:]
    total = int(calibrate.stdout.split("lines=")[1].split()[0])
    assert total > 100
    rng = random.Random(SEED)
    outcomes: dict[str, int] = {"killed": 0, "completed": 0, "finalised_on_restart": 0}
    for rid, version in records[1:]:
        proc = _child(tmp_path, rid, version, rng.randint(1, total))
        assert proc.returncode in (0, 9), proc.stderr[-2000:]
        outcomes["killed" if proc.returncode == 9 else "completed"] += 1
        if _restart(tmp_path, rid, version) == "finalised":
            outcomes["finalised_on_restart"] += 1
    assert outcomes["killed"] >= KILLS - 2, outcomes  # k can pass the end of a slightly shorter run

    out = tmp_path / "output"
    rows = [json.loads(line) for line in lines(out / "records.jsonl")]
    assert sorted(r["record_id"] for r in rows) == sorted(
        rid for rid, _ in records
    )  # none missing, none twice
    assert len(lines(out / "images.jsonl")) == (KILLS + 1) * IMAGES
    assert csv_rows(out / "records.csv") == KILLS + 1 and csv_rows(out / "images.csv") == (KILLS + 1) * IMAGES
    ctx = make_ctx(tmp_path)
    try:
        assert_outputs_consistent(out, ctx)
    finally:
        ctx.db.dispose()
    print(f"kill test: {total} traced lines per finalise; outcomes {outcomes}")
