"""Age from the matched report's patient-details lines (SPEC §6.4 rule 6, rules 1.1, D-067). TR-ELIG-01.

Used only when the DICOM header has no usable PatientAge or PatientBirthDate. The report has already been
matched to the study by ID (SPEC §6.2), so reading its age never matches a report on age (non-negotiable 16).
Only the first lines of the original text are searched (the patient-details block at the top of the report);
an age written in the findings ("a 3-year-old fracture") is never read. Memory only: the value is used for the
screen and the output PatientAge, never logged.
"""

from __future__ import annotations

import re

HEAD_LINES = 12
# A bare "M" is never months: in "Age/Sex: 48 M" it means male. Months need "mo", "mth" or "month".
_UNIT = r"(?P<unit>years?|yrs?|y|months?|mths?|mos?|weeks?|wks?|w|days?|d)"
# "Age: 48", "Age/Sex: 48Y/M", "Age : 48 Yrs", "48 Y / M", "48Y/F", "Sex/Age: M/48Y"
_LABELLED = re.compile(r"\bage\b[^:\n]{0,8}[:\-]\s*(?:[MF]\s*/\s*)?(?P<n>\d{1,3})\s*" + _UNIT + r"?\b", re.I)
_SEX_PAIR = re.compile(r"(?<![\w/])(?P<n>\d{1,3})\s*" + _UNIT + r"\s*/\s*[MF]\b", re.I)
_UNITS = {"y": "Y", "m": "M", "w": "W", "d": "D"}


def _code(n: str, unit: str | None) -> str | None:
    value = int(n)
    if value <= 0 or value > 130:
        return None
    return f"{value:03d}{_UNITS[(unit or 'y')[0].lower()]}"


def age_from_report(text: str | None) -> str:
    """The patient's age as a DICOM AS value (e.g. ``048Y``) from the report's details block, or ''."""
    if not text:
        return ""
    head = "\n".join(text.splitlines()[:HEAD_LINES])
    for pattern in (_LABELLED, _SEX_PAIR):
        if m := pattern.search(head):
            if code := _code(m.group("n"), m.group("unit")):
                return code
    return ""
