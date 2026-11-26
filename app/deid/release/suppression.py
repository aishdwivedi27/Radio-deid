"""Small-group suppression and the cohort filter (SPEC §13.2, §13.6). TR-SGS-01..03, TR-LIC-03.

Candidate records are grouped by (age_band, sex, body part, shifted study year, finding_category) and
counted by distinct ``patient_code``. Records in a group with fewer than k patients are withheld from this
release only; they stay finalised and may qualify later. Rows are the finalised ``records.jsonl`` rows.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

Row = Mapping[str, Any]
FILTER_KEYS = ("modality", "body_part", "age_band", "sex", "finding_category", "year_from", "year_to")


def study_year(row: Row) -> str:
    date = str(row.get("study_date") or "")
    return date[:4] if len(date) >= 4 else ""


def group_key(row: Row) -> tuple[str, str, str, str, str]:
    return (
        str(row.get("age_band") or ""),
        str(row.get("patient_sex") or ""),
        str(row.get("body_part") or "").upper(),
        study_year(row),
        str(row.get("finding_category") or ""),
    )


@dataclass
class Suppressed:
    kept: list[Row] = field(default_factory=list)
    withheld: list[Row] = field(default_factory=list)
    groups_withheld: int = 0
    smallest_kept_group: int | None = None  # distinct patients in the smallest group left


def suppress(rows: Iterable[Row], k: int) -> Suppressed:
    groups: dict[tuple[str, ...], list[Row]] = defaultdict(list)
    for row in rows:
        groups[group_key(row)].append(row)
    out = Suppressed()
    for key in sorted(groups):
        members = groups[key]
        patients = len({r["patient_code"] for r in members})
        if patients < k:
            out.withheld.extend(members)
            out.groups_withheld += 1
        else:
            out.kept.extend(members)
            if out.smallest_kept_group is None or patients < out.smallest_kept_group:
                out.smallest_kept_group = patients
    return out


def smallest_group(rows: Sequence[Row]) -> int | None:
    """Distinct patients in the smallest group of ``rows`` (for the gate's own re-check of G8)."""
    groups: dict[tuple[str, ...], set[str]] = defaultdict(set)
    for row in rows:
        groups[group_key(row)].add(str(row["patient_code"]))
    return min((len(v) for v in groups.values()), default=None)


def validate_filter(f: Mapping[str, Any] | None) -> dict[str, Any]:
    """The cohort filter (TR-LIC-03), with known keys only. Raises ValueError naming the bad key."""
    if not f:
        return {}
    unknown = sorted(set(f) - set(FILTER_KEYS))
    if unknown:
        raise ValueError(f"unknown filter key(s): {', '.join(unknown)}")
    out = {k: v for k, v in f.items() if v not in (None, "")}
    for k in ("year_from", "year_to"):
        if k in out:
            out[k] = int(out[k])
    if "year_from" in out and "year_to" in out and out["year_from"] > out["year_to"]:
        raise ValueError("year_from is after year_to")
    return out


def matches(row: Row, f: Mapping[str, Any]) -> bool:
    year = study_year(row)
    checks = (
        "modality" not in f or str(f["modality"]).upper() in row.get("modalities", []),
        "body_part" not in f or str(f["body_part"]).upper() == str(row.get("body_part") or "").upper(),
        "age_band" not in f or f["age_band"] == row.get("age_band"),
        "sex" not in f or str(f["sex"]).upper() == str(row.get("patient_sex") or "").upper(),
        "finding_category" not in f or f["finding_category"] == row.get("finding_category"),
        "year_from" not in f or (year.isdigit() and int(year) >= f["year_from"]),
        "year_to" not in f or (year.isdigit() and int(year) <= f["year_to"]),
    )
    return all(checks)
