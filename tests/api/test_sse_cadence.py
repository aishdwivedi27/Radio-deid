"""SSE progress cadence (SPEC §8: a progress update at least every 2 s). TR-PERF-01.

The stream runs against a simulated clock: each DB read costs 0.1 s and each poll sleep advances the clock
by its full length, so the test measures the worst-case gap between two messages without waiting.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.api import sse
from app.services.jobs import query

QUERY_S = 0.1  # a slow DB read on a busy station


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


def _collect(
    monkeypatch: pytest.MonkeyPatch, script: list[str], read_s: float = QUERY_S
) -> list[tuple[float, str]]:
    """Run the stream over ``script`` (one entry per poll: "" = nothing new, else an event type)."""
    clock, polls = Clock(), iter(script)
    seq = [0]

    def events_since(_ctx: Any, _job: str, _seq: int) -> list[SimpleNamespace]:
        clock.now += read_s
        kind = next(polls, "finished")
        if not kind:
            return []
        seq[0] += 1
        return [SimpleNamespace(seq=seq[0], type=kind, data={"n": seq[0]})]

    def progress(_ctx: Any, _job: str) -> dict[str, int]:
        clock.now += read_s
        return {"done": seq[0]}

    async def fake_sleep(seconds: float) -> None:
        clock.now += seconds
        await asyncio.sleep(0)

    monkeypatch.setattr(query, "events_since", events_since)
    monkeypatch.setattr(query, "progress", progress)
    monkeypatch.setattr(sse, "time", SimpleNamespace(monotonic=clock.monotonic))
    monkeypatch.setattr(sse, "asyncio", SimpleNamespace(sleep=fake_sleep))

    async def run() -> list[tuple[float, str]]:
        start, out = clock.now, []
        async for msg in sse.stream(cast(Any, SimpleNamespace()), "J-TEST", 0):
            out.append((clock.now - start, msg.split("\n")[1 if msg.startswith("id:") else 0]))
        return out

    return asyncio.run(run())


def _max_gap(times: list[float]) -> float:
    edges = [0.0, *times]
    return max(b - a for a, b in zip(edges, edges[1:], strict=False))


def test_quiet_job_gets_progress_within_2_s(monkeypatch: pytest.MonkeyPatch) -> None:  # TR-PERF-01
    script = [""] * 40 + ["record_ready"] + [""] * 13 + ["finished"]
    msgs = _collect(monkeypatch, script)
    assert any("event: progress" in m for _, m in msgs)
    assert msgs[-1][1] == "event: finished"
    assert _max_gap([t for t, _ in msgs]) < 2.0


def test_events_reset_the_quiet_timer(monkeypatch: pytest.MonkeyPatch) -> None:  # TR-PERF-01
    msgs = _collect(monkeypatch, ["record_start", "", "record_ready", "", "finished"])
    assert [m for _, m in msgs] == ["event: record_start", "event: record_ready", "event: finished"]


def test_slow_reads_still_within_2_s(monkeypatch: pytest.MonkeyPatch) -> None:  # TR-PERF-01
    msgs = _collect(monkeypatch, [""] * 30 + ["finished"], read_s=0.2)
    assert _max_gap([t for t, _ in msgs]) < 2.0
