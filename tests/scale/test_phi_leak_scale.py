"""T20 at scale (Phase 7; CLAUDE.md rules 1, 2, 3, 5, 9; SPEC §3.2, §5, §6). TR-SEC-02, TR-QA-04, TR-QA-05,
TR-REL-NF-01. Marker ``slow``: run by ``check_all -Release`` (``pytest -m slow``).

``tools/make_scale_batch.py`` writes 200 synthetic studies (``DEID_SCALE_STUDIES`` changes the number) with
varied fake Indian patients, burned-in text in varied places and reports in every format. One folder job
with OCR and NER on; a test reviewer approves every record over the API; a second job re-sends 15 studies
unchanged and 5 with a new slice, and the 5 new versions are approved too. Then:

- ``assert_outputs_consistent`` passes and the row counts are exact (no missing or duplicate rows);
- 0 planted values in every output byte: DICOM headers (and every other byte of the file except the pixel
  data), the pixels of every CR and US image and every preview read back by OCR, reports, ``record.json``,
  JSONL and CSV, the database file (audit table included), the audit rows, the log files and captured logs.
"""

from __future__ import annotations

import io
import json
import os
import re
from pathlib import Path
from typing import Any

import numpy as np
import pydicom
import pytest
from PIL import Image

from app.deid.ocr import engine, mask
from app.deid.ocr.detect import to8
from app.services.jobs import run
from app.store.models.audit import AuditEvent
from tests.api.conftest import ROLE_USERS
from tests.deid.test_phi_leak_core import _header_text, _original_uids
from tests.helpers.outputs import assert_outputs_consistent
from tests.review.conftest import Site, approve, pending_ids, start_job
from tools.make_scale_batch import build

pytestmark = pytest.mark.slow
STUDIES = int(os.environ.get("DEID_SCALE_STUDIES", "200"))
NUMBER = re.compile(r"(?<![0-9a-z])\d{6,}(?![0-9a-z])")
UID = re.compile(r"\d+(?:\.\d+){3,}")


def _approve_all(site: Site) -> int:
    site.clients["reviewer"] = site.station.login(ROLE_USERS["reviewer"])  # the job outlived the idle timeout
    done = 0
    while ids := pending_ids(site):
        for rid in ids:
            r = approve(site.clients["reviewer"], rid)
            assert r.status_code == 200, (rid, r.text)
            done += 1
    return done


def _dicom_text(path: Path) -> str:
    """Every byte of the file except the pixel data, plus the decoded header values."""
    ds = pydicom.dcmread(path)
    header = _header_text(path)
    if "PixelData" in ds:
        del ds.PixelData
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return header + "\n" + buf.getvalue().decode("latin-1")


def _ocr(image: np.ndarray) -> str:
    rgb = np.dstack([image] * 3) if image.ndim == 2 else image[..., :3]
    return " ".join(text for _, text, _ in engine.run(np.ascontiguousarray(rgb, dtype=np.uint8)))


def _pixel_text(path: Path) -> str:
    ds = pydicom.dcmread(path)
    if ds.Modality not in ("CR", "DX", "US"):
        return ""  # CT and MR phantoms carry no burned-in text
    frames, mono1, _ = mask._frames(ds)
    assert mask.text_remaining(ds) == 0, path.name
    return _ocr(to8(frames[0], mono1))


def _file_text(p: Path) -> tuple[str, int, int]:
    if p.suffix == ".dcm":
        return _dicom_text(p) + "\n" + _pixel_text(p), 1, 0
    if p.suffix == ".png":
        return _ocr(np.asarray(Image.open(p).convert("RGB"))), 0, 1
    return p.read_bytes().decode("latin-1"), 0, 0


def _output_texts(site: Site) -> tuple[dict[str, str], int, int]:
    """Text of every file under output/, app_data/ (outside secure/) and logs/, keyed by relative path."""
    texts: dict[str, str] = {}
    dicoms = images = 0
    for base in (site.ctx.paths.output_root, site.ctx.paths.app_data_dir, site.data / "logs"):
        for p in sorted(base.rglob("*")) if base.exists() else []:
            if p.is_relative_to(site.ctx.paths.secure_dir):
                continue  # exclusions.csv keeps plain source paths by design (SPEC §6.4)
            rel = p.relative_to(site.data).as_posix()
            texts[rel] = p.name
            if p.is_file() and not p.name.endswith(".lock"):
                text, d, i = _file_text(p)
                texts[rel] += "\n" + text
                dicoms, images = dicoms + d, images + i
    return texts, dicoms, images


def _where(texts: dict[str, str], plan: dict[str, Any], uids: set[str]) -> dict[str, list[str]]:
    return {rel: hits for rel, text in texts.items() if (hits := _hits(text, plan, uids))}


def _audit_text(site: Site) -> str:
    with site.ctx.db.session() as s:
        rows = s.query(AuditEvent).order_by(AuditEvent.id).all()
        return "\n".join(
            json.dumps({c.name: str(getattr(e, c.name)) for c in e.__table__.columns}) for e in rows
        )


def _hits(blob: str, plan: dict[str, Any], uids: set[str]) -> list[str]:
    low = blob.lower()
    found = [n for n in plan["text_needles"] if n.lower() in low]
    found += sorted(set(NUMBER.findall(low)) & set(plan["number_needles"]))
    found += sorted(set(UID.findall(blob)) & uids)
    return found


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_t20_scale_batch(
    site: Site, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    monkeypatch.setattr(run, "OCR_ENABLED", True)
    monkeypatch.setattr(run, "NER_ENABLED", True)
    plan = build(site.inbox / "scale", STUDIES)
    batch, resend = site.inbox / "scale" / "inbox" / "batch", site.inbox / "scale" / "inbox" / "resend"
    uids = set(_original_uids(batch)) | set(_original_uids(resend))

    start_job(site, batch)
    assert _approve_all(site) == STUDIES
    start_job(site, resend)
    assert _approve_all(site) == plan["resend"]["new_version"]

    out = site.ctx.paths.output_root
    summary = assert_outputs_consistent(out, site.ctx)
    records = _rows(out / "records.jsonl")
    assert len(records) == STUDIES + plan["resend"]["new_version"]
    assert len({(r["record_id"], r["record_version"]) for r in records}) == len(records)  # no duplicate rows
    with_report = sum(1 for r in records if r["record_version"] == 1 and r["report"]["present"])
    assert with_report == STUDIES - plan["report_formats"]["none"]  # every format matched by ID

    texts, dicoms, previews = _output_texts(site)
    assert dicoms > STUDIES and previews >= STUDIES
    assert _where(texts, plan, uids) == {}
    assert _hits(_audit_text(site), plan, uids) == []
    assert _hits(caplog.text, plan, uids) == []
    print(f"scale: {len(records)} record rows, {dicoms} DICOM files, {previews} previews, summary {summary}")
