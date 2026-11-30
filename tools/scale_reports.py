"""Report writers and burned-in text for ``tools/make_scale_batch.py`` (Phase 7 scale test). Synthetic only.

Reports are written in every format the app reads (SPEC §6.2): txt, docx with a table, text PDF, scanned PDF
and mixed PDF (a text page and a scanned page). Burned-in text goes into one corner or edge band per study.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pydicom

REPORT_KINDS = ("txt", "docx", "text_pdf", "scanned_pdf", "mixed_pdf", "patient_txt", "none")
FINDINGS = {
    "CR": ["Multiple rounded opacities in both lungs.", "Cardiac silhouette within normal limits."],
    "LEG": ["Eccentric lytic lesion with a thin sclerotic margin in the distal tibia.", "No fracture."],
    "US": ["Liver normal in size and echotexture.", "Both kidneys normal in size."],
    "CT": ["A 9 mm solid nodule in the left lower lobe.", "No mediastinal lymphadenopathy."],
    "MR": ["Small joint effusion; menisci intact.", "No bone marrow oedema."],
}


def burn_at(path: Path, lines: list[str], where: str) -> None:
    """Burn text into one corner or edge band of the image (positions vary per study)."""
    from PIL import Image, ImageDraw, ImageFont

    ds = pydicom.dcmread(path)
    arr = ds.pixel_array.astype(np.int32)
    h, w = arr.shape[-2:]
    size = max(14, w // 55)
    font = ImageFont.load_default(size=size)  # same pixels on every OS (D-015)
    block_h = int(size * 1.4) * len(lines)
    x = int(w * 0.03) if where in ("tl", "bl", "top") else int(w * 0.55)
    y = int(h * 0.03) if where in ("tl", "tr", "top") else h - block_h - int(h * 0.03)
    if where == "top":
        x = int(w * 0.30)
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    for k, text in enumerate(lines):
        draw.text((x, y + k * int(size * 1.4)), text, fill=255, font=font)
    on = np.asarray(mask) > 128
    arr[on] = arr.min() if str(ds.PhotometricInterpretation) == "MONOCHROME1" else arr.max()
    ds.PixelData = arr.astype(ds.pixel_array.dtype).tobytes()
    ds.save_as(path, enforce_file_format=True)


def _header_lines(v: dict[str, Any]) -> list[str]:
    doctor = v["ref"].replace("^", " ").replace("Dr ", "Dr. ")
    return [
        v["centre"] + ", " + v["city"].upper(),
        f"Patient Name: {v['first']} {v['last']}",
        f"UHID: {v['id']}    Accession: {v['acc']}",
        f"DOB: {v['dob_slash']}    Sex: {v['sex']}",
        f"Ref By: {doctor}",
        f"Mobile: +91 {v['phone'][:5]} {v['phone'][5:]}",
        f"Address: {v['addr']}",
        "",
    ]


def _body_lines(kind: str) -> list[str]:
    a, b = FINDINGS[kind]
    return ["FINDINGS:", a, b, "", "IMPRESSION:", a, "", "Dr. Farhan Qureshi, MD Radiology"]


def _mixed_pdf(path: Path, first: list[str], second: list[str]) -> None:
    """Page 1 has a text layer; page 2 is a scanned image (the reader must OCR it)."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    c.setAuthor("Dr Sowmya Hegde")
    y = A4[1] - 60
    for line in first:
        c.setFont("Helvetica", 11)
        c.drawString(50, y, line)
        y -= 18
    c.showPage()
    img = Image.new("L", (1654, 2339), 255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=30)
    for k, line in enumerate(second):
        draw.text((120, 140 + k * 52), line, fill=0, font=font)
    c.drawImage(ImageReader(img), 0, 0, width=A4[0], height=A4[1])
    c.save()


def write_report(fx: ModuleType, folder: Path, reports: Path, v: dict[str, Any], kind: str, fmt: str) -> None:
    head, body = _header_lines(v), _body_lines(kind)
    if fmt == "txt":
        (folder / "report.txt").write_text("\n".join(head + body) + "\n", encoding="utf-8")
    elif fmt == "patient_txt":
        (reports / f"DEMO-{v['id']}.txt").write_text("\n".join(head + body) + "\n", encoding="utf-8")
    elif fmt == "docx":
        import docx

        d = docx.Document()
        table = d.add_table(rows=0, cols=2)
        for line in head[1:7]:
            label, _, value = line.partition(":")
            cells = table.add_row().cells
            cells[0].text, cells[1].text = label, value.strip()
        for line in body:
            d.add_paragraph(line)
        d.save(str(reports / f"{v['acc']}_report.docx"))
    elif fmt == "text_pdf":
        fx.text_pdf(reports / f"{v['acc']}.pdf", head + body)
    elif fmt == "scanned_pdf":
        fx.scanned_pdf(folder / f"{v['acc']}.pdf", head + body)
    elif fmt == "mixed_pdf":
        _mixed_pdf(reports / f"{v['acc']}_report.pdf", head, body)
