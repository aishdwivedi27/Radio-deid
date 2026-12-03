"""``python -m app demo-figures``: before/after PNGs per sample record (SPEC §11). Synthetic data only.

Ported from ``reference/demo/make_comparison_poc.py``. For each study in the generated sample inbox the
real pipeline (``process_study``: screen, OCR masking, allowlist rebuild, report redaction) runs into a
temporary folder with a fixed **demo key** (never the centre's key, so no figure carries a pseudonym that
also exists in the centre's records). One figure per record, ``before_after_<record_id>.png``: the source
image as exported (viewer corner text, header fields, report) beside the first released image
``<image_id>.dcm`` and its redacted report. Finding markers are drawn on the figure only; the temporary
DICOM files are deleted with the folder and nothing is written to the output folder or the database.

The input must pass ``demo_guard.check_inbox`` (marker file + every DICOM file synthetic). Printed lines
carry record IDs and counts only.
"""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pydicom

from app.deid.index import index_input
from app.deid.pipeline import process_study
from app.deid.report.match import match_reports
from app.deid.report.read import read_report
from app.deid.types import DeidSettings, StudyGroup
from app.services.maintenance.demo_guard import GuardResult, check_inbox
from app.services.maintenance.demo_render import Markers, compose, panel

DEMO_KEY = hashlib.sha256(b"deid-station demo-figures key: synthetic sample inbox only").digest()
# Finding markers for the two public NEMA radiographs, in original pixel coordinates (from the prototype).
CASES = {
    "CR_export_0923/IMG0001": Markers(
        "Chest X-ray (PA)",
        "Finding: multiple bilateral rounded pulmonary nodules",
        circles=[(460, 1135, 115), (1468, 848, 95), (1418, 1152, 90), (1343, 653, 80)],
    ),
    "misc/leg.dcm": Markers(
        "Right leg X-ray (AP)",
        "Finding: non-ossifying fibroma, distal tibia",
        boxes=[(760, 970, 950, 1250)],
    ),
}
NO_REPORT = "(no report matched: images only)"


@dataclass
class FiguresResult:
    guard: GuardResult
    written: list[Path] = field(default_factory=list)
    skipped: int = 0  # excluded studies or studies with no releasable image
    refused_out: bool = False

    @property
    def ok(self) -> bool:
        return self.guard.ok and not self.refused_out


def _within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _source(group: StudyGroup, series: int | None, instance: int | None) -> Path:
    for f in group.files:
        if f.series_number == series and f.instance_number == instance:
            return f.path
    return sorted(group.files, key=lambda f: (f.series_number or 0, f.instance_number or 0))[0].path


def _figure(inbox: Path, out: Path, group: StudyGroup, report: Path | None, pending: Path) -> Path | None:
    rec = process_study(group, report, DEMO_KEY, DeidSettings(job_id="J-DEMO"), pending)
    if rec.folder is None or not rec.image_rows:
        return None
    first = rec.image_rows[0]
    after = pydicom.dcmread(rec.folder / f"{first['image_id']}.dcm")
    src = _source(group, first.get("series_number"), first.get("instance_number"))
    before = pydicom.dcmread(src)
    rel = src.relative_to(inbox).as_posix()
    markers = CASES.get(rel) or Markers(f"{after.get('Modality', 'OT')} study")
    report_after = rec.folder / f"{rec.record_id}_report.txt"
    text_after = report_after.read_text(encoding="utf-8") if report_after.is_file() else NO_REPORT
    text_before = read_report(report).text if report else NO_REPORT
    caption = f"{first['image_id']}.dcm  ({rec.status}, {len(rec.image_rows)} image(s) in the record)"
    figure = compose(
        markers,
        panel(before, markers, True, text_before, "as exported by the centre"),
        panel(after, markers, False, text_after, caption),
    )
    path = out / f"before_after_{rec.record_id}.png"
    figure.save(path)
    return path


def make_figures(
    inbox: Path, out: Path, forbidden: tuple[Path, ...] = (), log: Callable[[str], None] = print
) -> FiguresResult:
    """``forbidden``: folders the figures must not be written into (the output folder and app_data)."""
    inbox, out = inbox.resolve(), out.resolve()
    result = FiguresResult(check_inbox(inbox))
    if not result.guard.ok:
        log(result.guard.message())
        return result
    if any(_within(out, root.resolve()) for root in (inbox, *forbidden)):
        result.refused_out = True
        log("Refused: the figures show fake identifiers; write them outside the input, output and app_data.")
        return result
    out.mkdir(parents=True, exist_ok=True)
    index = index_input(inbox)
    matches = match_reports(index)
    with tempfile.TemporaryDirectory(prefix="deid-demo-") as tmp:
        for i, group in enumerate(index.studies):
            path = _figure(inbox, out, group, matches.by_study.get(i), Path(tmp) / "pending")
            if path is None:
                result.skipped += 1
                continue
            result.written.append(path)
            log(f"wrote {path.name}")
    log(f"demo figures: {len(result.written)} written, {result.skipped} skipped (excluded or no image)")
    return result
