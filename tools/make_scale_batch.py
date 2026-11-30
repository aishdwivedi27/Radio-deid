#!/usr/bin/env python3
"""Synthetic batch for the Phase 7 scale PHI and consistency test (SPEC §9 T20 at scale). Synthetic data only.

Writes, under the output folder:

- ``inbox/batch/``: N studies (default 200) with varied fake Indian patients. Modalities CR chest and CR leg
  (the public NEMA radiographs with fake details stamped on), US, CT and MR (phantoms). Burned-in text sits
  in a different corner or edge band per study. Reports come in every format, matched by ID only (SPEC §6.2):
  txt in the study folder (folder tier), docx with a table, text PDF, scanned PDF, mixed PDF (a text page and
  a scanned page), a txt named by the patient ID (patient tier), or no report. Some patients have two
  studies; some CT studies carry a dose screen (excluded image); folders hold export junk.
- ``inbox/resend/``: re-sends after approval. Most are byte-identical copies (duplicates: no new rows); a
  few CT studies gain one slice (version 2).
- No study meets an exclusion rule (adults only; MR of the knee, not the face-bearing head), so every
  study reaches review.
- ``planted.json``: every planted value (outside the inbox) plus expected counts, for the test.

Every DICOM file carries ``InstitutionName = "SYNTHETIC-DEMO"`` and a ``PatientID`` starting ``DEMO-``.

Usage (PowerShell and zsh alike): ``python tools/make_scale_batch.py <out_dir> [--studies 200] [--seed 7]``
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import random
import shutil
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pydicom
from pydicom.uid import generate_uid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.scale_reports import REPORT_KINDS, burn_at, write_report  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
MR_SOP = "1.2.840.10008.5.1.4.1.1.4"
FIRST = [
    "Ramesh",
    "Lakshmi",
    "Ananya",
    "Sanjay",
    "Priyanka",
    "Venkatesh",
    "Kavitha",
    "Harish",
    "Deepika",
    "Mahesh",
    "Shalini",
    "Rajendra",
    "Sunitha",
    "Prakash",
    "Bhavana",
    "Naveen",
    "Geetha",
    "Arvind",
    "Swathi",
    "Ganesh",
    "Rekha",
    "Suresh",
    "Pooja",
    "Dinesh",
    "Nandini",
    "Vikram",
    "Meenakshi",
]
LAST = [
    "Sharma",
    "Iyer",
    "Patel",
    "Reddy",
    "Nair",
    "Mukherjee",
    "Banerjee",
    "Kulkarni",
    "Deshpande",
    "Chatterjee",
    "Pillai",
    "Naidu",
    "Choudhary",
    "Srinivasan",
    "Krishnan",
    "Bhattacharya",
    "Agarwal",
    "Joshi",
    "Menon",
    "Gowda",
    "Thakur",
    "Saxena",
    "Trivedi",
    "Mishra",
    "Pandey",
    "Rajput",
]
DOCTORS = [
    "Dr^Meenakshi^Kulkarni",
    "Dr^Arjun^Raghavan",
    "Dr^Neha^Gupta",
    "Dr^Farhan^Qureshi",
    "Dr^Sowmya^Hegde",
    "Dr^Tarun^Malhotra",
]
STREETS = [
    ("Shanti Nagar", "Pune", "411014"),
    ("Anna Salai", "Chennai", "600002"),
    ("Civil Lines", "Lucknow", "226001"),
    ("Banjara Hills", "Hyderabad", "500034"),
    ("Salt Lake Sector", "Kolkata", "700091"),
    ("Koramangala Block", "Bengaluru", "560034"),
    ("Navrangpura", "Ahmedabad", "380009"),
    ("Malviya Nagar", "Jaipur", "302017"),
]
CENTRES = ["SUNRISE DIAGNOSTICS PVT LTD", "LOTUS IMAGING CENTRE", "GANGA SCAN AND LAB"]


def _fixture() -> ModuleType:
    path = REPO / "tests/fixtures/make_sample_data.py"
    spec = importlib.util.spec_from_file_location("make_sample_data", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _patient(rng: random.Random, n: int) -> dict[str, Any]:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    street, city, pin = rng.choice(STREETS)
    year, month, day = rng.randint(1945, 2004), rng.randint(1, 12), rng.randint(1, 28)
    phone = f"9{rng.randint(100000000, 999999999)}"
    return {
        "name": f"{last}^{first}",
        "first": first,
        "last": last,
        "sex": rng.choice("MF"),
        "id": f"UHID-{70000000 + n * 7919 % 29999999:08d}",
        "dob": f"{year}{month:02d}{day:02d}",
        "dob_slash": f"{day:02d}/{month:02d}/{year}",
        "phone": phone,
        "street": street,
        "city": city,
        "pin": pin,
        "addr": f"House {rng.randint(2, 98)}, {street}, {city} {pin}",
        "ref": rng.choice(DOCTORS),
        "centre": rng.choice(CENTRES),
    }


def _study_values(p: dict[str, Any], i: int, rng: random.Random) -> dict[str, Any]:
    return dict(
        p,
        acc=f"ACC-{300000 + i * 37:06d}",
        study_date=f"2026{rng.randint(1, 10):02d}{rng.randint(1, 28):02d}",
    )


def _ct_or_mr(
    fx: ModuleType, folder: Path, v: dict[str, Any], modality: str, slices: int, dose: bool
) -> None:
    sop = fx.CT if modality == "CT" else MR_SOP
    study, series = generate_uid(), generate_uid()
    extra = {
        "BodyPartExamined": "CHEST" if modality == "CT" else "KNEE",
        "SliceThickness": 5.0,
        "PixelSpacing": [0.7, 0.7],
        "ImageOrientationPatient": [1, 0, 0, 0, 1, 0],
        "StudyDescription": f"{modality} STUDY - {v['first'].upper()} {v['last'].upper()}",
        "InstitutionAddress": _centre_address(v),
    }
    if modality == "CT":
        extra.update(RescaleIntercept=-1024, RescaleSlope=1, KVP=120)
    else:
        extra.update(MagneticFieldStrength=1.5, EchoTime=90.0, RepetitionTime=4000.0)
    for k in range(1, slices + 1):
        fx.make(
            folder / f"{modality}{k:04d}.dcm",
            sop,
            modality,
            v,
            study,
            series,
            3,
            k,
            fx.phantom(96, blob=k == 2),
            ImagePositionPatient=[0, 0, k * 5.0],
            **extra,
        )
    if dose:
        fx.make(
            folder / "DOSE_SUMMARY.dcm",
            fx.SC,
            modality,
            v,
            study,
            generate_uid(),
            999,
            1,
            fx.phantom(96, False),
            ImageType=["DERIVED", "SECONDARY", "SCREEN SAVE"],
        )


def _centre_address(v: dict[str, Any]) -> str:
    """The report letterhead's centre, also in the DICOM header as at a real centre (InstitutionName holds
    the SYNTHETIC-DEMO marker). Report redaction takes identifiers from the study's own header (SPEC A2)."""
    return f"{v['centre']}, {v['city']}"


def write_study(fx: ModuleType, root: Path, i: int, v: dict[str, Any], kind: str, where: str) -> Path:
    folder = root / "batch" / f"export_{i:03d}"
    folder.mkdir(parents=True, exist_ok=True)
    burned = [f"{v['last'].upper()} {v['first'].upper()}", f"{v['id']}  {v['dob_slash']}", v["centre"]]
    if kind in ("CR", "LEG"):
        src = "chest_pa_RG1.dcm" if kind == "CR" else "tibia_RG3.dcm"
        extra = {
            "ViewPosition": "PA" if kind == "CR" else "AP",
            "InstitutionAddress": _centre_address(v),
            "StudyDescription": f"XR - {v['first'].upper()} {v['last'].upper()}",
            # NEMA sources carry 1992-1995 dates; once shifted, one could equal a planted 8-digit DOB
            "ContentDate": v["study_date"],
            "InstanceCreationDate": v["study_date"],
        }
        if kind == "LEG":
            extra["BodyPartExamined"] = "LEG"
        fx.stamp_real(fx.SAMPLES / src, folder / "IMG0001", v, generate_uid(), 2, **extra)
        burn_at(folder / "IMG0001", burned, where)
    elif kind == "US":
        fx.make(
            folder / "us_0001.dcm",
            fx.US,
            "US",
            v,
            generate_uid(),
            generate_uid(),
            1,
            1,
            fx.phantom(384, False),
            BurnedInAnnotation="YES",
            BodyPartExamined="ABDOMEN",
            InstitutionAddress=_centre_address(v),
        )
        burn_at(folder / "us_0001.dcm", burned[:2], where)
    else:
        _ct_or_mr(fx, folder, v, kind, 4 if kind == "CT" else 3, dose=kind == "CT" and i % 5 == 0)
    if i % 9 == 0:
        (folder / "Thumbs.db").write_bytes(b"\x00junk")
    return folder


def _kind_of(i: int, n: int) -> str:
    share = [("CR", 0.20), ("LEG", 0.10), ("US", 0.20), ("CT", 0.30), ("MR", 0.20)]
    edge, pos = 0.0, i / n
    for kind, part in share:
        edge += part
        if pos < edge:
            return kind
    return "MR"


def _needles(v: dict[str, Any]) -> tuple[list[str], list[str]]:
    doctor = v["ref"].split("^")[1:]
    text = [
        v["first"],
        v["last"],
        v["id"],
        v["acc"],
        v["dob_slash"],
        v["street"],
        f"{v['city']} {v['pin']}",
        f"{v['phone'][:5]} {v['phone'][5:]}",
        *doctor,
        f"DEMO-{v['id']}",
        v["centre"],
    ]
    numbers = [v["phone"], v["dob"], v["id"].split("-")[1]]  # 8+ digits; 6-digit values only with a label
    return text, numbers


def build(out: Path, studies: int = 200, seed: int = 7) -> dict[str, Any]:
    fx = _fixture()
    rng = random.Random(seed)
    np.random.seed(seed)
    root = out / "inbox"
    if root.exists():
        shutil.rmtree(root)
    (root / "batch" / "reports").mkdir(parents=True)
    text: set[str] = {
        "SYNTHETIC-DEMO",
        "Farhan",
        "Qureshi",
        "Sowmya",
        "Hegde",
        "Sunil",
        "Sunrise Diagnostics",
        "MG Road",
        "Pune 411001",
    }  # also planted by the fixture's make() and stamp_real()
    numbers: set[str] = set()
    two_study: dict[int, dict[str, Any]] = {}
    counts = {kind: 0 for kind in REPORT_KINDS}
    folders: list[tuple[int, str, Path]] = []
    corners = ("tl", "tr", "bl", "br", "top")
    for i in range(studies):
        kind, fmt = _kind_of(i, studies), REPORT_KINDS[i % len(REPORT_KINDS)]
        if i % 10 == 3 and fmt != "patient_txt":
            p = two_study.setdefault(i % 30, _patient(rng, i))  # same patient again: same patient_code
        else:
            p = _patient(rng, i)
        v = _study_values(p, i, rng)
        folder = write_study(fx, root, i, v, kind, corners[i % len(corners)])
        write_report(fx, folder, root / "batch" / "reports", v, kind, fmt)
        counts[fmt] += 1
        folders.append((i, kind, folder))
        t, nums = _needles(v)
        text |= set(t)
        numbers |= set(nums)
    resend = _resend(fx, root, folders)
    (root / "batch" / "DICOMDIR_notes.csv").write_text("exported,by,modality\n", encoding="utf-8")
    (root / ".sample_inbox_marker").write_text("generated by make_scale_batch.py - demo/test data only\n")
    plan = {"studies": studies, "report_formats": counts, "resend": resend,
            "text_needles": sorted(text), "number_needles": sorted(numbers)}  # fmt: skip
    (out / "planted.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    return plan


def _resend(fx: ModuleType, root: Path, folders: list[tuple[int, str, Path]]) -> dict[str, int]:
    """15 byte-identical re-sends (images only) and 5 CT studies with one new slice."""
    dup, new = 0, 0
    for i, kind, folder in folders:
        if kind in ("CT", "MR") and dup < 15 and i % 4 == 1:
            shutil.copytree(folder, root / "resend" / f"dup_{i:03d}", ignore=_only_dicom)
            dup += 1
        elif kind == "CT" and new < 5 and i % 4 == 2:
            target = root / "resend" / f"more_{i:03d}"
            shutil.copytree(folder, target, ignore=_only_dicom)
            last = pydicom.dcmread(folder / "CT0004.dcm")
            last.SOPInstanceUID = last.file_meta.MediaStorageSOPInstanceUID = generate_uid()
            last.InstanceNumber, last.ImagePositionPatient = 5, [0, 0, 25.0]
            last.save_as(target / "CT0005.dcm", enforce_file_format=True)
            new += 1
    return {"duplicate": dup, "new_version": new}


def _only_dicom(_folder: str, names: list[str]) -> list[str]:
    return [n for n in names if not (n.endswith(".dcm") or n.startswith("IMG")) or n == "DOSE_SUMMARY.dcm"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--studies", type=int, default=200)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    plan = build(args.out, args.studies, args.seed)
    print(
        f"{plan['studies']} synthetic studies in {args.out / 'inbox'}; formats {plan['report_formats']}; "
        f"re-sends {plan['resend']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
