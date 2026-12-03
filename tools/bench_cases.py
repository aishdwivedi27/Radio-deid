"""Synthetic inputs for ``tools/bench.py`` (SPEC §8 timings). Synthetic data only.

Every DICOM file carries ``InstitutionName = "SYNTHETIC-DEMO"`` and a ``PatientID`` starting ``DEMO-``
(the sample-data builder writes both). Fake patient details are stamped and burned in so OCR has real
work to do; nothing here is printed by the bench.

- ``cr_study``: the public NEMA chest radiograph scaled up to ``side`` px, with three burned-in lines.
- ``mg_study``: a mammography-sized phantom (``side`` x 0.83 ``side``) with two burned-in lines.
- ``ct_study``: ``slices`` CT slices of 512 x 512 (no OCR for CT, SPEC §6.1).
- ``build_cohort``: an ethics approval, a fresh OPT_OUT list, a licensee and a passed re-identification
  test, then ``n`` finalised CR/MR records spread over age bands, sexes and body parts (SPEC §13.2 groups).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import shutil
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pydicom
from pydicom.uid import ExplicitVRLittleEndian, generate_uid

from app.auth.errors import Actor
from app.services.context import ServiceContext
from tools.scale_reports import burn_at

REPO = Path(__file__).resolve().parents[1]
MG_SOP = "1.2.840.10008.5.1.4.1.1.1.2"
FAKE = {
    "name": "Iyer^Lakshmi",
    "id": "UHID-55012345",
    "dob": "19710214",
    "sex": "F",
    "addr": "House 12, Gandhi Road, Chennai 600017",
    "phone": "9840012345",
    "ref": "Dr^Arvind^Menon",
    "study_date": "20260815",
    "acc": "ACC-BENCH-01",
}
BURNED = ["IYER LAKSHMI", "UHID-55012345  14/02/1971", "SUNRISE DIAGNOSTICS"]


def fixture() -> ModuleType:
    path = REPO / "tests/fixtures/make_sample_data.py"
    spec = importlib.util.spec_from_file_location("make_sample_data", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _patient(acc: str) -> dict[str, Any]:
    return dict(FAKE, acc=acc)


def phantom(rows: int, cols: int) -> np.ndarray:
    """Smooth 12-bit body-like image with light noise (cheap: broadcasting, not a full mgrid)."""
    y = np.linspace(-1.0, 1.0, rows, dtype=np.float32)[:, None]
    x = np.linspace(-1.0, 1.0, cols, dtype=np.float32)[None, :]
    img = 800 + 1600 * np.exp(-((x / 0.7) ** 2 + (y / 0.8) ** 2))
    noise = np.random.default_rng(0).normal(0, 20, (rows, cols)).astype(np.float32)
    return np.clip(img + noise, 0, 4095).astype(np.uint16)


def _upscale(path: Path, side: int) -> None:
    from PIL import Image

    ds = pydicom.dcmread(path)
    arr = ds.pixel_array
    h, w = arr.shape[-2:]
    scale = side / max(h, w)
    size = (round(w * scale), round(h * scale))
    big = np.asarray(Image.fromarray(arr.astype(np.int32)).resize(size, Image.Resampling.BILINEAR))
    ds.Rows, ds.Columns = big.shape
    ds.PixelData = big.astype(arr.dtype).tobytes()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    for kw in ("PixelSpacing", "ImagerPixelSpacing"):
        if kw in ds:
            del ds[kw]
    ds.save_as(path, enforce_file_format=True)


def cr_study(fx: ModuleType, folder: Path, side: int = 3000) -> Path:
    v = _patient("ACC-BENCH-CR")
    target = folder / "IMG0001"
    fx.stamp_real(fx.SAMPLES / "chest_pa_RG1.dcm", target, v, generate_uid(), 2, ViewPosition="PA")
    _upscale(target, side)
    burn_at(target, BURNED, "tl")
    return folder


def mg_study(fx: ModuleType, folder: Path, side: int = 4000) -> Path:
    v = _patient("ACC-BENCH-MG")
    target = folder / "MG0001.dcm"
    arr = phantom(side, int(side * 0.83))
    extra = {"BodyPartExamined": "BREAST", "ViewPosition": "CC", "ImageLaterality": "L"}
    fx.make(target, MG_SOP, "MG", v, generate_uid(), generate_uid(), 1, 1, arr, **extra)
    burn_at(target, BURNED[:2], "tr")
    return folder


def ct_study(fx: ModuleType, folder: Path, slices: int = 300, size: int = 512) -> Path:
    v = _patient("ACC-BENCH-CT")
    study, series = generate_uid(), generate_uid()
    arr = phantom(size, size)
    extra = {
        "BodyPartExamined": "CHEST",
        "SliceThickness": 1.0,
        "PixelSpacing": [0.7, 0.7],
        "ImageOrientationPatient": [1, 0, 0, 0, 1, 0],
        "RescaleIntercept": -1024,
        "RescaleSlope": 1,
        "KVP": 120,
    }
    for k in range(1, slices + 1):
        pos = [0, 0, k * 1.0]
        fx.make(
            folder / f"CT{k:04d}.dcm",
            fx.CT,
            "CT",
            v,
            study,
            series,
            3,
            k,
            arr,
            ImagePositionPatient=pos,
            **extra,
        )
    return folder


# --- release cohort (SPEC §13) ---------------------------------------------------------------------------

AGES = (25, 33, 41, 47, 52, 58, 63, 71)
PARTS = (("CR", "CHEST"), ("CR", "HAND"), ("MR", "KNEE"))
MR_SOP = "1.2.840.10008.5.1.4.1.1.4"
CUSTODIAN = Actor("u_custodian", frozenset({"custodian"}))
REVIEWER = Actor("u_reviewer", frozenset({"reviewer"}))
CATEGORY = "NORMAL"


def open_ctx(root: Path) -> ServiceContext:
    return ServiceContext.open(root / "output", root / "app_data")


def _cohort_study(fx: ModuleType, root: Path, i: int) -> Path:
    modality, part = PARTS[i % len(PARTS)]
    uhid = f"BX{i:05d}"  # PatientID DEMO-BX00001: no short numeric token (A2 would match image IDs)
    age = AGES[(i // 6) % len(AGES)]
    v = dict(FAKE, name="Rao^Kiran", id=uhid, acc=f"ACC-{uhid}", sex="MF"[i % 2], dob=f"{2026 - age}0101")
    folder = root / "in" / uhid
    sop = fx.CR if modality == "CR" else MR_SOP
    extra = {"BodyPartExamined": part, "PatientAge": f"{age:03d}Y"}
    arr = phantom(64, 64)
    fx.make(folder / "IM0001", sop, modality, v, generate_uid(), generate_uid(), 1, 1, arr, **extra)
    return folder


def _finalise_one(ctx: ServiceContext, folder: Path, key: bytes) -> bool:
    from app.deid.index import index_input
    from app.deid.report.match import match_reports
    from app.deid.types import DeidSettings
    from app.services.records.approve import record_decision
    from app.services.records.finalise import finalise
    from app.services.records.ingest import ingest_study

    index = index_input(folder)
    [group] = index.studies
    fast = DeidSettings(job_id="J-BENCH", ocr_enabled=False, ner_enabled=False)
    res = ingest_study(ctx, group, match_reports(index).by_study.get(0), key, fast)
    if res.status != "awaiting_review" or not res.version:
        return False
    record_decision(ctx, res.record_id, res.version, REVIEWER.user_id, "approved", CATEGORY)
    return finalise(ctx, res.record_id, res.version, REVIEWER.user_id, CATEGORY).status == "finalised"


def _governance(ctx: ServiceContext, n: int) -> None:
    from app.services.governance import licensees, reid_tests
    from app.services.governance.ethics import ApprovalInput, record_approval
    from app.services.records.withdraw import add_flags

    d, today = dt.date, dt.date.today()
    approval = ApprovalInput(
        committee_name="Synthetic Bench EC",
        approval_ref="EC-BENCH",
        protocol_version="1.0",
        approval_date=d(2026, 1, 1),
        expiry_date=d(2028, 1, 1),
        archive_start=d(2020, 1, 1),
        waiver_cutoff=d(2026, 12, 31),
        cohort_cap=max(1000, n * 2),
        cap_unit="studies",
        notice_start=d(2026, 1, 1),
        optout_window_days=60,
        legal_opinion=True,
        legal_opinion_date=d(2026, 1, 2),
    )
    record_approval(ctx, approval, CUSTODIAN.user_id)
    add_flags(ctx, "OPT_OUT", [("P000000000000", None, None)], CUSTODIAN.user_id)  # a fresh list (G3)
    lic = licensees.LicenseeInput(
        legal_name="Synthetic Bench Labs",
        type="licensee",
        channel="direct",
        dac_approval_ref="DAC-BENCH-01",
        dac_approval_date=today - dt.timedelta(days=30),
        ec_notified_date=today - dt.timedelta(days=1),
        licence_ref="LIC-BENCH",
        licence_start=today - dt.timedelta(days=30),
        licence_expiry=today + dt.timedelta(days=365),
    )
    licensees.create_licensee(ctx, CUSTODIAN, "LAB-01", lic)
    for m in ("CR", "MR"):
        test = reid_tests.ReidInput(m, "Synthetic Red Team", today, "linkage attempt", 50, 0)
        reid_tests.record_test(ctx, CUSTODIAN, test)


def build_cohort(
    root: Path, key: bytes, n: int, progress: Callable[[int, int], None] | None = None
) -> dict[str, int]:
    """``n`` finalised records plus the governance facts a release needs. Returns counts."""
    fx, ctx, done = fixture(), open_ctx(root), 0
    try:
        _governance(ctx, n)
        for i in range(n):
            folder = _cohort_study(fx, root, i)
            done += _finalise_one(ctx, folder, key)
            shutil.rmtree(folder)
            if progress and (i + 1) % 250 == 0:
                progress(i + 1, n)
    finally:
        ctx.db.dispose()
    stamp = f"{n} {done} {dt.date.today().isoformat()}"
    (root / "COHORT_DONE").write_text(stamp + "\n", encoding="utf-8")
    return {"requested": n, "finalised": done}
