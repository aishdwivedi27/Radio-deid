"""Catalogue export for marketplaces: aggregate counts only (SPEC §13.5). TR-CAT-01, TR-CAT-02, TR-SGS-04.

Cells by modality, body part, age band, sex, finding category and shifted year. No images, reports,
record IDs or patient codes. Every count of a cell with fewer than k patients is shown as ``<k`` (``<5`` at
the default k), the same k as release suppression.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from app.deid.release.suppression import study_year

COLUMNS = (
    "modality",
    "body_part",
    "age_band",
    "sex",
    "finding_category",
    "year",
    "patients",
    "records",
    "images",
)


@dataclass(frozen=True)
class Catalogue:
    rows: list[dict[str, str]]
    suppressed_cells: int
    shown_records: int


def cell_of(row: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        "+".join(sorted(row.get("modalities") or [])),
        str(row.get("body_part") or "").upper(),
        str(row.get("age_band") or ""),
        str(row.get("patient_sex") or ""),
        str(row.get("finding_category") or ""),
        study_year(row),
    )


def build(rows: Iterable[Mapping[str, Any]], k: int) -> Catalogue:
    patients: dict[tuple[str, ...], set[str]] = defaultdict(set)
    records: dict[tuple[str, ...], int] = defaultdict(int)
    images: dict[tuple[str, ...], int] = defaultdict(int)
    for row in rows:
        key = cell_of(row)
        patients[key].add(str(row["patient_code"]))
        records[key] += 1
        images[key] += int(row.get("n_images") or 0)
    out, hidden, shown = [], 0, 0
    small = f"<{k}"
    for key in sorted(patients):
        n = len(patients[key])
        values = (str(n), str(records[key]), str(images[key])) if n >= k else (small, small, small)
        if n < k:
            hidden += 1
        else:
            shown += records[key]
        out.append(dict(zip(COLUMNS, (*key, *values), strict=True)))
    return Catalogue(out, hidden, shown)


def to_csv(cat: Catalogue) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(cat.rows)
    return buf.getvalue().encode("utf-8")
