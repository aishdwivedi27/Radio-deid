"""Drawing for the before/after demo figures (SPEC §11).

Ported from ``reference/demo/make_comparison_poc.py``.

Changes from the prototype: Pillow's bundled scalable font on every OS (no system font paths, D-015), the
new naming (``record_id`` / ``image_id`` in the AFTER panel, SPEC §3), the image row's ``image_id`` under
the AFTER image, and finding markers drawn on the figure only (never written into a DICOM file).
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field
from functools import cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pydicom.dataset import Dataset

NAVY, SLATE, RED, GREEN, AMBER = (28, 43, 58), (51, 65, 85), (176, 58, 46), (46, 125, 90), (255, 196, 61)
WIDTH, PANEL = 1640, 800
Font = ImageFont.FreeTypeFont | ImageFont.ImageFont


@cache
def font(size: int) -> Font:
    return ImageFont.load_default(size=size)  # bundled with Pillow: same pixels on every OS


@dataclass
class Markers:
    """Finding markers in ORIGINAL pixel coordinates: circles (x, y, r) and boxes (x0, y0, x1, y1)."""

    title: str = ""
    finding: str = ""
    circles: list[tuple[int, int, int]] = field(default_factory=list)
    boxes: list[tuple[int, int, int, int]] = field(default_factory=list)


@dataclass
class Panel:
    image: Image.Image
    rows: list[tuple[str, str]]
    report: str
    caption: str = ""


def render(ds: Dataset, size: int = 760) -> tuple[Image.Image, float]:
    a = ds.pixel_array
    if a.ndim == 3 and int(ds.get("SamplesPerPixel", 1) or 1) == 1:
        a = a[0]  # multi-frame: first frame
    a = a.astype(np.float32)
    if a.ndim == 3:
        a = a.mean(axis=-1)
    lo, hi = np.percentile(a, 1), np.percentile(a, 99)
    a = np.clip((a - lo) / max(float(hi - lo), 1e-6), 0, 1) * 255
    if str(ds.get("PhotometricInterpretation", "")) == "MONOCHROME1":
        a = 255 - a
    im = Image.fromarray(a.astype(np.uint8)).convert("RGB")
    scale = size / max(im.size)
    return im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale)))), scale


def draw_markers(im: Image.Image, scale: float, m: Markers) -> None:
    d = ImageDraw.Draw(im)
    for x, y, r in m.circles:
        box = [(x - r) * scale, (y - r) * scale, (x + r) * scale, (y + r) * scale]
        d.ellipse(box, outline=AMBER, width=3)
    for x0, y0, x1, y1 in m.boxes:
        d.rectangle([x0 * scale, y0 * scale, x1 * scale, y1 * scale], outline=AMBER, width=3)


def overlay(im: Image.Image, corners: dict[str, list[str]]) -> None:
    """Viewer-style corner text (what a DICOM viewer shows from the header)."""
    d, f = ImageDraw.Draw(im), font(15)
    w, h = im.size
    for pos, lines in corners.items():
        for i, text in enumerate(lines):
            tw = d.textlength(text, font=f)
            x = 10 if "l" in pos else w - tw - 10
            y = 10 + i * 20 if "t" in pos else h - 10 - (len(lines) - i) * 20
            d.rectangle([x - 3, y - 1, x + tw + 3, y + 18], fill=(0, 0, 0))
            d.text((x, y), text, font=f, fill=(255, 255, 255))


def g(ds: Dataset, kw: str, default: str = "-") -> str:
    v = ds.get(kw, None)
    return str(v).replace("^", " ") if v not in (None, "") else default


def fmt_date(s: str) -> str:
    return f"{s[6:8]}/{s[4:6]}/{s[0:4]}" if len(s) == 8 and s.isdigit() else s


def _corners(ds: Dataset, identified: bool) -> dict[str, list[str]]:
    view = f"{g(ds, 'Modality')}  {g(ds, 'ViewPosition', '')}".strip()
    if identified:
        return {
            "tl": [
                g(ds, "PatientName"),
                f"ID: {g(ds, 'PatientID')}",
                f"DOB: {fmt_date(g(ds, 'PatientBirthDate'))}",
            ],
            "tr": [g(ds, "InstitutionAddress")[:40], f"Acc: {g(ds, 'AccessionNumber')}"],
            "bl": [f"Ref: {g(ds, 'ReferringPhysicianName')}", f"Tel: {g(ds, 'PatientTelephoneNumbers')}"],
            "br": [view, g(ds, "StudyDescription")[:40]],
        }
    return {
        "tl": [f"Patient: {g(ds, 'PatientID')}", f"Age: {g(ds, 'PatientAge')}  Sex: {g(ds, 'PatientSex')}"],
        "tr": [f"Record: {g(ds, 'AccessionNumber')}", f"Date (shifted): {fmt_date(g(ds, 'StudyDate'))}"],
        "bl": [f"Identity removed: {g(ds, 'PatientIdentityRemoved')}"],
        "br": [view],
    }


def header_rows(ds: Dataset) -> list[tuple[str, str]]:
    private = sum(1 for el in ds if el.tag.is_private)
    return [
        ("Patient name", g(ds, "PatientName")),
        ("Patient ID / UHID", g(ds, "PatientID")),
        ("Date of birth", fmt_date(g(ds, "PatientBirthDate"))),
        ("Age / Sex", f"{g(ds, 'PatientAge', 'from DOB')} / {g(ds, 'PatientSex')}"),
        ("Address", g(ds, "PatientAddress")),
        ("Phone", g(ds, "PatientTelephoneNumbers")),
        ("Institution address", g(ds, "InstitutionAddress")),
        ("Referring doctor", g(ds, "ReferringPhysicianName")),
        ("Accession no.", g(ds, "AccessionNumber")),
        ("Study date", fmt_date(g(ds, "StudyDate"))),
        ("Study UID", g(ds, "StudyInstanceUID")[:34]),
        ("Header fields / private", f"{len(ds)} / {private}"),
    ]


def panel(ds: Dataset, markers: Markers, identified: bool, report: str, caption: str = "") -> Panel:
    img, scale = render(ds)
    draw_markers(img, scale, markers)
    overlay(img, _corners(ds, identified))
    return Panel(img, header_rows(ds), report, caption)


def _report_lines(text: str, limit: int = 20) -> list[str]:
    lines: list[str] = []
    for ln in text.splitlines():
        lines += textwrap.wrap(ln, 88) or [""]
    return lines[:limit]


def _draw_header(d: ImageDraw.ImageDraw, m: Markers) -> None:
    d.rectangle([0, 0, WIDTH, 56], fill=NAVY)
    d.text((24, 14), f"{m.title}: what de-identification changes", font=font(24), fill=(255, 255, 255))
    if m.finding:
        x = WIDTH - 24 - d.textlength(m.finding, font=font(17))
        d.text((x, 19), m.finding, font=font(17), fill=AMBER)
    labels = [
        ("BEFORE: identified, as exported by the centre", RED),
        ("AFTER: de-identified, as released to an AI buyer", GREEN),
    ]
    for i, (label, colour) in enumerate(labels):
        x = 20 + i * (WIDTH // 2 - 10)
        d.rectangle([x, 68, x + PANEL, 100], fill=colour)
        d.text((x + 12, 73), label, font=font(18), fill=(255, 255, 255))


def compose(m: Markers, before: Panel, after: Panel) -> Image.Image:
    ih = max(before.image.height, after.image.height)
    height = 110 + ih + 54 + 12 * 26 + 40 + 20 * 19 + 60
    canvas = Image.new("RGB", (WIDTH, height), (255, 255, 255))
    d = ImageDraw.Draw(canvas)
    _draw_header(d, m)
    cols, y0 = [20, WIDTH // 2 + 10], 108
    for x, p in zip(cols, (before, after), strict=True):
        canvas.paste(Image.new("RGB", (PANEL, ih), (0, 0, 0)), (x, y0))
        canvas.paste(p.image, (x + (PANEL - p.image.width) // 2, y0 + (ih - p.image.height) // 2))
        d.text((x, y0 + ih + 6), p.caption, font=font(14), fill=SLATE)
    _draw_rows(d, cols, y0 + ih + 34, before, after)
    d.text(
        (20, height - 32),
        "Demo only: public NEMA test radiographs and synthetic images carrying FAKE patient details; "
        "reports are fictional. Amber marks show the finding and are not written into the released image.",
        font=font(13),
        fill=SLATE,
    )
    return canvas


def _draw_rows(d: ImageDraw.ImageDraw, cols: list[int], y: int, before: Panel, after: Panel) -> None:
    for x in cols:
        d.text((x, y), "DICOM header (key fields)", font=font(16), fill=SLATE)
    y += 28
    for (k, vb), (_, va) in zip(before.rows, after.rows, strict=True):
        changed = vb != va
        d.text((cols[0], y), k, font=font(14), fill=SLATE)
        d.text((cols[0] + 230, y), vb[:52], font=font(14), fill=RED if changed else SLATE)
        d.text((cols[1], y), k, font=font(14), fill=SLATE)
        d.text((cols[1] + 230, y), va[:52], font=font(14), fill=GREEN if changed else SLATE)
        y += 26
    y += 12
    for x in cols:
        d.text((x, y), "Report (first lines)", font=font(16), fill=SLATE)
    y += 26
    for x, p in zip(cols, (before, after), strict=True):
        for j, ln in enumerate(_report_lines(p.report)):
            d.text((x, y + j * 19), ln, font=font(13), fill=(31, 41, 51))
