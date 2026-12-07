"""Mandatory reviewer checkboxes and the approval-note rule (SPEC §6.3). TR-REV-02, TR-REV-05, TR-REV-06.

Pure: computed from the pending record row and its review flags, so the review queue and the approve action
use the same list. Approval is refused until every required box is ticked; a note is required whenever a
review flag is present (A7-I, PREGNANCY_CHECK, AGE_CHECK or any flag added later).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

A7_INTERIOR = "A7-I"
PREGNANCY_CHECK = "PREGNANCY_CHECK"
AGE_CHECK = "AGE_CHECK"  # no age in the header or the matched report (rules 1.1, D-067)
NO_REPORT_BANNER = "No report — report-based exclusion rules were not applied."

CHECK_LABELS: dict[str, str] = {
    "patient_is_adult": "Patient is 18 or over (no age in the header or the report)",
    "no_pregnancy_visible": "No pregnancy visible",
    "no_face_visible": "No face visible",
    "face_released_as_scanned": (
        "Face may be present: head scan not defaced, released as scanned under the centre's responsibility"
    ),
    "no_sensitive_context": "No recognisable person, medico-legal or sensitive context noticed",
    "pixels_checked": "Pixels checked: no identifying text remains",
}
FACE_MODALITIES = frozenset({"CT", "MR"})


@dataclass(frozen=True)
class Requirements:
    checks: tuple[str, ...]
    note_required: bool
    full_view_required: bool  # every masked image must be opened at full size (A7-I)

    def as_dict(self) -> dict[str, Any]:
        return {
            "required_checks": [{"code": c, "label": CHECK_LABELS[c]} for c in self.checks],
            "note_required": self.note_required,
            "full_view_required": self.full_view_required,
        }


def requirements(row: Mapping[str, Any], flags: Sequence[str]) -> Requirements:
    modalities = {str(m).upper() for m in row.get("modalities") or []}
    checks: list[str] = ["patient_is_adult"] if AGE_CHECK in flags else []
    if PREGNANCY_CHECK in flags:
        checks.append("no_pregnancy_visible")
    if (row.get("qa") or {}).get("face_in_scan"):  # rules 1.3 (D-068): acknowledged, not denied
        checks.append("face_released_as_scanned")
    elif modalities & FACE_MODALITIES:
        checks.append("no_face_visible")
    checks.append("no_sensitive_context")
    if A7_INTERIOR in flags:
        checks.append("pixels_checked")
    return Requirements(tuple(checks), note_required=bool(flags), full_view_required=A7_INTERIOR in flags)


def missing(req: Requirements, ticked: Mapping[str, bool], note: str | None) -> list[str]:
    """Codes still missing: unticked boxes, then ``approval_note`` if a note is required and empty."""
    out = [c for c in req.checks if ticked.get(c) is not True]
    if req.note_required and not (note or "").strip():
        out.append("approval_note")
    return out


def no_report(row: Mapping[str, Any]) -> bool:
    return not bool((row.get("report") or {}).get("present"))
