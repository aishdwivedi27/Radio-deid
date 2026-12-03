#!/usr/bin/env python3
"""Performance bench against SPEC §8 (TR-PERF-01, TR-PERF-02). Synthetic data only.

Times, on this computer:

- ``ocr_load``: first RapidOCR call (model load) and the Presidio/spaCy load, once per worker process;
- ``cr``: one CR image (default 3000 px) with full-resolution OCR masking and re-OCR, target < 10 s;
- ``mg``: one MG image (default 4000 px), target < 25 s;
- ``ct``: one CT study (default 300 slices of 512 x 512), target < 3 min;
- ``screen``: the eligibility screen per study (each study above), target < 1 s;
- ``gate``: release gate and small-group suppression over a cohort (default 2,000 finalised records,
  the tested limit, D-058), target < 30 s; packaging the zip is timed separately and has no SPEC target.

Each study is timed through ``process_study`` (screen, OCR mask, allowlist rebuild, report, preview,
A1-A7, C1-C8) after the OCR and NER models are loaded, as in a running worker. OCR time is split out by
wrapping ``app.deid.ocr.engine.run``. Output is timings and counts only: no patient value is printed.

Usage (PowerShell and zsh alike):
    python tools/bench.py [--work <dir>] [--only cr,mg,ct,screen,gate] [--records 2000]
                          [--reuse-cohort] [--json <file>] [--strict]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess  # nosec B404 - fixed argv, read-only system probes
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TARGETS = {"cr": 10.0, "mg": 25.0, "ct": 180.0, "screen": 1.0, "gate": 30.0}
CASES = ("ocr_load", "cr", "mg", "ct", "screen", "gate")


class Timed:
    """Wrap ``module.name`` and add up its calls and seconds (restored on exit)."""

    def __init__(self) -> None:
        self.calls = 0
        self.seconds = 0.0


@contextmanager
def timed(module: ModuleType, name: str) -> Iterator[Timed]:
    original: Callable[..., Any] = getattr(module, name)
    stats = Timed()

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            stats.calls += 1
            stats.seconds += time.perf_counter() - start

    setattr(module, name, wrapper)
    try:
        yield stats
    finally:
        setattr(module, name, original)


def _probe(argv: list[str]) -> str:
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=10, check=False)  # nosec B603
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip()


def _ram_gb() -> float | None:
    if sys.platform == "win32":
        import ctypes

        class _Mem(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "avail", "page", "apage", "virt", "avirt", "aext")
            ]

        mem = _Mem()
        mem.dwLength = ctypes.sizeof(_Mem)
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
        return round(mem.total / 2**30, 1) if ok else None
    if sys.platform == "darwin":
        raw = _probe(["sysctl", "-n", "hw.memsize"])
        return round(int(raw) / 2**30, 1) if raw.isdigit() else None
    try:
        line = next(x for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemTotal"))
        return round(int(line.split()[1]) / 2**20, 1)
    except (OSError, StopIteration, ValueError):
        return None


def peak_mb() -> float | None:
    """Peak resident memory of this process so far (working set on Windows)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class _Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (n, ctypes.c_size_t)
                for n in ("Peak", "WorkingSet", "QPPaged", "QPaged", "QPNon", "QNon", "Page", "PeakPage")
            ]

        c = _Counters()
        c.cb = ctypes.sizeof(_Counters)
        k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        ok = psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
        return round(c.Peak / 2**20, 1) if ok else None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / 2**20 if sys.platform == "darwin" else peak / 2**10, 1)


def _cpu() -> str:
    system = platform.system()
    if system == "Windows":
        name = _probe(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"])
        return name.splitlines()[0].strip() if name else platform.processor()
    if system == "Darwin":
        return _probe(["sysctl", "-n", "machdep.cpu.brand_string"]) or platform.machine()
    for line in Path("/proc/cpuinfo").read_text().splitlines() if Path("/proc/cpuinfo").exists() else []:
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def machine() -> dict[str, Any]:
    return {
        "os": platform.platform(),
        "cpu": _cpu(),
        "logical_cpus": os.cpu_count(),
        "ram_gb": _ram_gb(),
        "python": platform.python_version(),
    }


def case_ocr_load() -> dict[str, Any]:
    import numpy as np

    from app.deid.ocr import engine
    from app.deid.report import ner

    out: dict[str, Any] = {"ocr_available": engine.available(), "ner_available": ner.available()}
    if out["ocr_available"]:
        cold = engine._engine is None  # noqa: SLF001 - the bench reports whether this was the first load
        start = time.perf_counter()
        engine.run(np.zeros((64, 64, 3), dtype=np.uint8))
        out["ocr_load_s"] = round(time.perf_counter() - start, 3)
        out["ocr_cold"] = cold
    if out["ner_available"]:
        start = time.perf_counter()
        ner._load()  # noqa: SLF001 - loads (or reuses) the one cached analyzer
        out["ner_load_s"] = round(time.perf_counter() - start, 3)
    return out


def time_study(name: str, folder: Path, work: Path, key: bytes) -> dict[str, Any]:
    from app.deid.index import index_input
    from app.deid.ocr import engine
    from app.deid.pipeline import process_study, screen_study
    from app.deid.types import DeidSettings, ScreenContext

    [group] = index_input(folder).studies
    pending = work / f"pending_{name}"
    shutil.rmtree(pending, ignore_errors=True)
    pending.mkdir(parents=True)
    start = time.perf_counter()
    screen_study(group, None, key, ScreenContext())
    screen_s = time.perf_counter() - start
    with timed(engine, "run") as ocr:
        start = time.perf_counter()
        rec = process_study(group, None, key, DeidSettings(job_id="J-BENCH"), pending)
        total = time.perf_counter() - start
    images = len(rec.image_rows) if getattr(rec, "image_rows", None) is not None else None
    return {
        "seconds": round(total, 2),
        "target_s": TARGETS.get(name),
        "status": rec.status,
        "images": images,
        "ocr_calls": ocr.calls,
        "ocr_s": round(ocr.seconds, 2),
        "screen_s": round(screen_s, 3),
        "findings": sorted({f.check for f in rec.findings}),
    }


def case_gate(
    work: Path, key: bytes, records: int, reuse: bool, log: Callable[[str], None]
) -> dict[str, Any]:
    from app.auth.errors import AppError
    from app.services.release import create
    from app.services.release.inputs import ReleaseRequest
    from tools.bench_cases import REVIEWER, build_cohort, open_ctx

    root = work / f"cohort_{records}"
    built = None
    if not (reuse and (root / "COHORT_DONE").exists()):
        shutil.rmtree(root, ignore_errors=True)
        start = time.perf_counter()
        counts = build_cohort(root, key, records, lambda i, n: log(f"  cohort {i}/{n}"))
        built = {**counts, "build_s": round(time.perf_counter() - start, 1)}
    ctx = open_ctx(root)
    out: dict[str, Any] = {"records": records, "cohort": built or "reused", "target_s": TARGETS["gate"]}
    try:
        for export in ("release", "catalogue"):
            out[export] = _one_export(ctx, create, ReleaseRequest(export, "LAB-01"), AppError, REVIEWER)
    finally:
        ctx.db.dispose()
    out["seconds"] = out["release"]["gate_s"]
    return out


def _one_export(
    ctx: Any, create: ModuleType, req: Any, app_error: type[Exception], actor: Any
) -> dict[str, Any]:
    names = ("apply_withdrawals", "select", "gate_input", "qa_failed", "_build")
    with timed_all(create, names) as stats:
        start = time.perf_counter()
        try:
            result = create.create_release(ctx, actor, req)
            outcome = {"state": result["state"], "records": result["manifest"]["counts"]["records"]}
        except app_error as exc:
            outcome = {"state": "refused", "code": getattr(exc, "code", ""), "detail": str(exc)[:120]}
        total = time.perf_counter() - start
    package_s = stats["_build"].seconds
    return {
        **outcome,
        "total_s": round(total, 2),
        "gate_s": round(total - package_s, 2),
        "package_s": round(package_s, 2),
        "steps_s": {n: round(stats[n].seconds, 2) for n in names if n != "_build"},
    }


@contextmanager
def timed_all(module: ModuleType, names: tuple[str, ...]) -> Iterator[dict[str, Timed]]:
    with ExitStack() as stack:
        yield {n: stack.enter_context(timed(module, n)) for n in names}


def run(args: argparse.Namespace, log: Callable[[str], None] = print) -> dict[str, Any]:
    from app.deid.keys import load_or_create_key
    from tools import bench_cases

    only = [c for c in CASES if c in set(args.only.split(","))] if args.only else list(CASES)
    work = Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix="deid-bench-"))
    work.mkdir(parents=True, exist_ok=True)
    key = load_or_create_key(work / "bench.key")
    fx = bench_cases.fixture()
    report: dict[str, Any] = {"machine": machine(), "cases": {}}
    log("bench: loading OCR and NER models")
    report["cases"]["ocr_load"] = case_ocr_load()  # always first: the study timings assume a warm worker
    builders: dict[str, Callable[[Path], Path]] = {
        "cr": lambda f: bench_cases.cr_study(fx, f, args.cr_side),
        "mg": lambda f: bench_cases.mg_study(fx, f, args.mg_side),
        "ct": lambda f: bench_cases.ct_study(fx, f, args.ct_slices),
    }
    screens = []
    for name, build in builders.items():
        if name not in only and "screen" not in only:
            continue
        folder = work / "inbox" / name
        shutil.rmtree(folder, ignore_errors=True)
        log(f"bench: {name}")
        res = time_study(name, build(folder), work, key)
        screens.append(res["screen_s"])
        if name in only:
            report["cases"][name] = res
    if "screen" in only and screens:
        report["cases"]["screen"] = {"seconds": max(screens), "per_study_s": screens, "target_s": 1.0}
    if "gate" in only:
        log(f"bench: gate over {args.records} records")
        report["cases"]["gate"] = case_gate(work, key, args.records, args.reuse_cohort, log)
    report["peak_mb"] = peak_mb()
    report["missed"] = [
        n for n, c in report["cases"].items() if c.get("target_s") and c.get("seconds", 0) >= c["target_s"]
    ]
    return report


def table(report: dict[str, Any]) -> str:
    rows = [f"{'case':<10}{'seconds':>10}{'target':>10}  result  notes"]
    for name, c in report["cases"].items():
        if "seconds" not in c:
            continue
        target = c.get("target_s")
        verdict = "-" if not target else ("MISS" if c["seconds"] >= target else "ok")
        notes = ""
        if "ocr_calls" in c:
            notes = f"status={c['status']} images={c['images']} ocr={c['ocr_calls']}x/{c['ocr_s']}s"
        elif name == "gate":
            rel, cat = c["release"], c["catalogue"]
            notes = f"release {rel['state']} pkg={rel['package_s']}s; catalogue gate={cat['gate_s']}s"
        rows.append(f"{name:<10}{c['seconds']:>10}{target or '':>10}  {verdict:<6}  {notes}")
    return "\n".join(rows)


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--work", help="working folder (default: a new temp folder)")
    p.add_argument("--only", help="comma list of: " + ",".join(CASES[1:]))
    p.add_argument("--cr-side", type=int, default=3000)
    p.add_argument("--mg-side", type=int, default=4000)
    p.add_argument("--ct-slices", type=int, default=300)
    p.add_argument("--records", type=int, default=2000)
    p.add_argument("--reuse-cohort", action="store_true", help="reuse a cohort already built in --work")
    p.add_argument("--json", help="also write the full report as JSON")
    p.add_argument("--strict", action="store_true", help="exit 1 when a SPEC §8 target is missed")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    report = run(args)
    print(json.dumps(report["machine"]))
    print(table(report))
    print(f"peak memory: {report.get('peak_mb')} MB")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    if report["missed"]:
        print("missed targets: " + ", ".join(report["missed"]))
    return 1 if args.strict and report["missed"] else 0


if __name__ == "__main__":
    sys.exit(main())
