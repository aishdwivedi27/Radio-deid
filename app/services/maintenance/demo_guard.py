"""Synthetic-only guard for ``python -m app demo-figures`` (SPEC §11, CLAUDE.md non-negotiable 10).

The demo figures show the BEFORE side with its (fake) identifiers, so they may only ever be made from the
generated sample inbox. The input is accepted only when:

- it holds the marker file written by ``make_sample_data.py`` (``.sample_inbox_marker``, "demo/test data
  only"), and
- it holds at least one DICOM file, and **every** DICOM file under it carries ``InstitutionName ==
  "SYNTHETIC-DEMO"`` and a ``PatientID`` starting ``DEMO-``.

A refusal names a reason code and counts only: never a path, a file name or a header value.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pydicom
from pydicom.errors import InvalidDicomError

from app.deid.eligibility.rules import is_synthetic
from app.deid.index import is_dicom

MARKER_FILE = ".sample_inbox_marker"
MARKER_TEXT = "demo/test data only"
REFUSED = "demo-figures runs only on the generated synthetic sample inbox (SYNTHETIC-DEMO / DEMO-)."


@dataclass(frozen=True)
class GuardResult:
    ok: bool
    reason: str = ""  # no_input | no_marker_file | no_dicom | unmarked_files | unreadable_files
    dicom_files: int = 0
    unmarked: int = 0

    def message(self) -> str:
        if self.ok:
            return f"synthetic sample inbox: {self.dicom_files} DICOM files, all marked"
        counts = f" ({self.unmarked} of {self.dicom_files} DICOM files)" if self.unmarked else ""
        return f"Refused: {REFUSED} Reason: {self.reason}{counts}."


def _has_marker(root: Path) -> bool:
    marker = root / MARKER_FILE
    try:
        return marker.is_file() and MARKER_TEXT in marker.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def check_inbox(root: Path) -> GuardResult:
    if not root.is_dir():
        return GuardResult(False, "no_input")
    if not _has_marker(root):
        return GuardResult(False, "no_marker_file")
    total = unmarked = unreadable = 0
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        if not is_dicom(path):
            continue
        total += 1
        try:
            ds = pydicom.dcmread(path, stop_before_pixels=True)
        except (InvalidDicomError, OSError, ValueError):
            unreadable += 1
            continue
        if not is_synthetic(ds):
            unmarked += 1
    if total == 0:
        return GuardResult(False, "no_dicom")
    if unmarked:
        return GuardResult(False, "unmarked_files", total, unmarked)
    if unreadable:
        return GuardResult(False, "unreadable_files", total, unreadable)
    return GuardResult(True, dicom_files=total)
