"""A small synthetic cohort for the release tests (SPEC §13): an active ethics approval, a fresh OPT_OUT
list, three licensees, passed re-identification tests for CR and MR, and finalised records:

- group A: 52 CR CHEST (female, 40-44, NORMAL), enough for a 50-record re-identification sample;
- group B: 4 CR HAND, a group below k = 5 (T11);
- group C: 6 MR KNEE (BRAIN would be quarantined as face-bearing).

Every study is synthetic (SYNTHETIC-DEMO, DEMO- IDs). Patient IDs are chosen so the shifted study year is
2026 for everyone (shift 1-243 days back from 2026-09-01), so the groups are exactly the ones above. The
cohort is built once; each test gets its own copy of the data folders.
"""

from __future__ import annotations

import datetime as dt
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app.auth.errors import Actor
from app.deid import pseudonyms as ps
from app.services.context import ServiceContext
from app.services.governance import licensees, reid_tests
from app.services.governance.ethics import ApprovalInput, record_approval
from app.services.records.withdraw import add_flags
from tests.deid.helpers import write_study
from tests.services.conftest import approve_finalise, ingest_folder, make_ctx

CUSTODIAN = Actor("u_custodian", frozenset({"custodian"}))
REVIEWER = Actor("u_reviewer", frozenset({"reviewer"}))
TODAY = dt.date.today()
GROUPS = {"A": ("CR", "CHEST", 52), "B": ("CR", "HAND", 4), "C": ("MR", "KNEE", 6)}


def approval(**kw: Any) -> ApprovalInput:
    d = dt.date
    base: dict[str, Any] = {
        "committee_name": "Synthetic Test EC",
        "approval_ref": "EC-TEST-REL",
        "protocol_version": "1.0",
        "approval_date": d(2026, 1, 1),
        "expiry_date": d(2028, 1, 1),
        "archive_start": d(2020, 1, 1),
        "waiver_cutoff": d(2026, 12, 31),
        "cohort_cap": 1000,
        "cap_unit": "studies",
        "notice_start": d(2026, 1, 1),
        "optout_window_days": 60,
        "legal_opinion": True,
        "legal_opinion_date": d(2026, 1, 2),
    }
    return ApprovalInput(**{**base, **kw})


def licensee(**kw: Any) -> licensees.LicenseeInput:
    base: dict[str, Any] = {
        "legal_name": "Synthetic Research Labs",
        "type": "licensee",
        "channel": "direct",
        "dac_approval_ref": "DAC-TEST-01",
        "dac_approval_date": TODAY - dt.timedelta(days=30),
        "ec_notified_date": TODAY - dt.timedelta(days=1),
        "licence_ref": "LIC-01",
        "licence_start": TODAY - dt.timedelta(days=30),
        "licence_expiry": TODAY + dt.timedelta(days=365),
    }
    return licensees.LicenseeInput(**{**base, **kw})


def reid(modality: str, reidentified: int = 0) -> reid_tests.ReidInput:
    return reid_tests.ReidInput(modality, "Synthetic Red Team", TODAY, "linkage attempt", 50, reidentified)


def _patients(key: bytes, prefix: str, n: int) -> list[str]:
    out: list[str] = []
    i = 0
    while len(out) < n:
        pid = f"DEMO-RX{prefix}{i:04d}"  # no short numeric token (A2 would match image IDs)
        if ps.shift_days(key, pid) < 244:  # stays in 2026
            out.append(pid)
        i += 1
    return out


@dataclass
class Cohort:
    ctx: ServiceContext
    root: Path
    key: bytes
    patients: dict[str, list[str]]

    def code(self, patient_id: str) -> str:
        return ps.patient_code(self.key, patient_id)


def _build(root: Path, key: bytes) -> dict[str, list[str]]:
    ctx = make_ctx(root)
    record_approval(ctx, approval(), CUSTODIAN.user_id)
    add_flags(ctx, "OPT_OUT", [("P000000000000", None, None)], CUSTODIAN.user_id)  # fresh list (G3)
    patients = {}
    for g, (modality, part, n) in GROUPS.items():
        patients[g] = _patients(key, g, n)
        for pid in patients[g]:
            folder = root / "in" / pid
            write_study(folder, 1, modality=modality, patient_id=pid, name="Rao^Kiran",
                        accession=f"ACC-{pid}", BodyPartExamined=part)  # fmt: skip
            [r] = ingest_folder(ctx, folder, key)
            assert r.status == "awaiting_review", (pid, r.status)
            assert approve_finalise(ctx, r.record_id, r.version or 0).status == "finalised"
    licensees.create_licensee(ctx, CUSTODIAN, "LAB-01", licensee())
    licensees.create_licensee(ctx, CUSTODIAN, "MKT-01", licensee(channel="marketplace"))
    licensees.create_licensee(ctx, CUSTODIAN, "RED-01", licensee(type="reid_tester"))
    for m in ("CR", "MR"):
        reid_tests.record_test(ctx, CUSTODIAN, reid(m))
    ctx.db.dispose()
    shutil.rmtree(root / "in")
    return patients


@pytest.fixture(scope="session")
def cohort_template(
    tmp_path_factory: pytest.TempPathFactory, key: bytes
) -> tuple[Path, dict[str, list[str]]]:
    root = tmp_path_factory.mktemp("cohort")
    return root, _build(root, key)


@pytest.fixture
def cohort(
    cohort_template: tuple[Path, dict[str, list[str]]], tmp_path: Path, key: bytes
) -> Iterator[Cohort]:
    template, patients = cohort_template
    root = tmp_path / "cohort"
    shutil.copytree(template, root)
    ctx = make_ctx(root)
    yield Cohort(ctx, root, key, patients)
    ctx.db.dispose()
