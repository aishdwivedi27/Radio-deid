"""T20 PHI leak test, release side (CLAUDE.md rules 1, 2, 9; SPEC §13.4, §13.5, §14). TR-SEC-02, TR-REL-01,
TR-CAT-01, TR-REID-01, TR-ECR-01.

On the synthetic cohort (every study planted with a name, an accession number, a DEMO- patient ID and
the SYNTHETIC-DEMO institution): a licensee release, an annotator release and catalogue (D-048, D-049), a
marketplace catalogue, a re-identification sample, the EC annual report, the audit CSV export and the
captured logs. Every zip member (DICOM headers parsed, the other files as raw text), every file in the
release folders and every file under ``output/`` are scanned: no planted value appears.
"""

from __future__ import annotations

import datetime as dt
import io
import zipfile

import pydicom
import pytest

from app.auth.errors import Actor
from app.services.auth import audit_view
from app.services.governance import licensees
from app.services.release.create import create_release
from app.services.release.inputs import ReleaseRequest
from app.services.release.query import zip_path
from app.services.reports import ec_annual
from app.store.audit import AuditFilter
from tests.release.conftest import CUSTODIAN, REVIEWER, TODAY, Cohort, licensee

AUDITOR = Actor("u_auditor", frozenset({"auditor"}))
PLANTED = ["Rao", "Kiran", "ACC-DEMO", "DEMO-RX", "SYNTHETIC-DEMO"]


def _needles(c: Cohort) -> list[str]:
    return PLANTED + [p for g in c.patients.values() for p in g]


def _dicom_text(data: bytes) -> str:
    ds = pydicom.dcmread(io.BytesIO(data))
    parts = [str(el.value) for el in ds.file_meta]
    parts += [str(el.value) for el in ds.iterall() if el.VR not in ("OB", "OW", "SQ")]
    return " ".join(parts)


def _zip_text(data: bytes) -> str:
    parts = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            parts.append(name)
            body = z.read(name)
            parts.append(_dicom_text(body) if name.endswith(".dcm") else body.decode("latin-1"))
    return "\n".join(parts)


def _leaks(blob: str, needles: list[str]) -> list[str]:
    low = blob.lower()
    return [n for n in needles if n.lower() in low]


def test_t20_releases_catalogues_reid_sample_ec_report_audit_logs(
    cohort: Cohort, caplog: pytest.LogCaptureFixture
) -> None:  # T20, TR-SEC-02
    caplog.set_level("DEBUG")
    ctx = cohort.ctx
    licensees.create_licensee(
        ctx,
        CUSTODIAN,
        "ANN-01",
        licensee(type="annotator", confidentiality_date=TODAY - dt.timedelta(days=2)),
    )
    made = [
        create_release(ctx, REVIEWER, ReleaseRequest("release", "LAB-01")),
        create_release(ctx, REVIEWER, ReleaseRequest("release", "ANN-01", filter={"modality": "MR"})),
        create_release(ctx, REVIEWER, ReleaseRequest("catalogue", "ANN-01")),
        create_release(ctx, REVIEWER, ReleaseRequest("catalogue", "MKT-01")),
        create_release(ctx, REVIEWER, ReleaseRequest("reid_sample", "RED-01", sample_size=50, modality="CR")),
    ]
    needles, blob = _needles(cohort), []
    dicoms = 0
    for out in made:
        rid = out["release_id"]
        data = zip_path(ctx, REVIEWER, rid).read_bytes()
        dicoms += sum(n.endswith(".dcm") for n in zipfile.ZipFile(io.BytesIO(data)).namelist())
        blob.append(_zip_text(data))
        for p in (ctx.paths.releases_dir / rid).iterdir():
            if p.suffix != ".zip":
                blob.append(p.read_bytes().decode("latin-1"))
        blob.append(repr(out))
    assert dicoms >= 52 + 6 + 50  # the scans were scanned, not only the CSVs
    for p in ctx.paths.output_root.rglob("*"):
        if p.is_file() and p.suffix not in (".zip", ".dcm", ".png", ".lock"):
            blob.append(p.read_bytes().decode("latin-1"))
    start, end = ec_annual.default_range()
    _, ec = ec_annual.build_zip(ctx, AUDITOR, start, end)
    blob.append(_zip_text(ec))
    blob.append("".join(audit_view.export_csv(ctx, AUDITOR, AuditFilter())))
    assert _leaks("\n".join(blob), needles) == []
    assert _leaks(caplog.text, needles) == []
