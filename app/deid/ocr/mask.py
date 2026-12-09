"""Mask burned-in text and verify by re-OCR (SPEC §6.1 A7, v0.4). TR-QA-05.

Port of ``reference/deid_prototype/ocr_mask.mask_dataset``:
- full-resolution OCR for both passes;
- every detected box masked with a small margin (⅕ line-height, at least 3 px; D-077), each text line
  struck through on its own; a word the detector missed next to it shows once its neighbour is masked, so
  the masked frames are OCR'd again (up to two extra passes) and new boxes are added to the mask;
- a box centred inside the image area (beyond the outer 12% border on every side) raises review flag A7-I;
- cine: first, middle and last frames OCR'd, the union masked on every frame;
- re-OCR on the masked frames; anything left fails A7 (the record, not just the image; DECISIONS D-013);
- the patient's burned-in age/sex is left readable (owner, D-076): the token's area, read with confidence on
  the full line, is restored after masking and the re-OCR ignores what it finds inside that area.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pydicom.dataset import Dataset
from pydicom.multival import MultiValue
from pydicom.uid import ExplicitVRLittleEndian

from app.deid.ocr.detect import Box, detect, detect_split, to8

BORDER_FRACTION = 0.12
PAD = 6  # slack when deciding a re-OCR box lies inside a kept age/sex area
MARGIN = 3  # least mask margin around a text box, px (D-077)
EXTRA_PASSES = 2  # OCR again after masking; new boxes are added to the mask (D-077)


@dataclass(frozen=True)
class MaskResult:
    regions: int  # boxes masked
    remaining: int  # boxes found by the re-OCR after masking
    interior: int  # masked boxes inside the image area (A7-I)

    @property
    def verified(self) -> bool:
        return self.remaining == 0


def widen(box: Box, width: int, height: int) -> Box:
    """The text box plus a small margin on every side: ⅕ line-height, at least ``MARGIN`` px (D-077).
    Each line is struck through on its own; a word the detector missed is found by the extra passes."""
    x0, y0, x1, y1 = box
    m = max(MARGIN, int(0.2 * (y1 - y0)))
    return max(0, x0 - m), max(0, y0 - m), min(width, x1 + m), min(height, y1 + m)


def is_interior(box: Box, width: int, height: int) -> bool:
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    mx, my = width * BORDER_FRACTION, height * BORDER_FRACTION
    return mx < cx < width - mx and my < cy < height - my


def _frames(ds: Dataset) -> tuple[np.ndarray, bool, list[int]]:
    arr = ds.pixel_array
    nframes = int(ds.get("NumberOfFrames", 1) or 1)
    frames = arr if nframes > 1 else arr[None, ...]
    mono1 = str(ds.get("PhotometricInterpretation", "")) == "MONOCHROME1"
    return frames, mono1, sorted({0, len(frames) // 2, len(frames) - 1})


def _inside(box: Box, keep: Box, slack: int) -> bool:
    return (
        box[0] >= keep[0] - slack and box[1] >= keep[1] - slack
        and box[2] <= keep[2] + slack and box[3] <= keep[3] + slack
    )  # fmt: skip


def _bands(lines: list[Box], height: int) -> list[tuple[int, int]]:
    """Horizontal strips around the text lines: each line ± half a line-height, overlapping strips joined."""
    spans = sorted((max(0, y0 - (y1 - y0) // 2), min(height, y1 + (y1 - y0) // 2)) for _, y0, _, y1 in lines)
    bands: list[tuple[int, int]] = []
    for a, b in spans:
        if bands and a <= bands[-1][1]:
            bands[-1] = (bands[-1][0], max(bands[-1][1], b))
        else:
            bands.append((a, b))
    return bands


def _found(
    frames: np.ndarray,
    mono1: bool,
    sample: list[int],
    keeps: list[Box] | None = None,
    lines: list[Box] | None = None,
) -> list[Box]:
    """Text boxes the OCR finds, except those lying inside a kept age/sex area (D-076): the first pass read
    that area confidently as the token; read alone, a small token is often misread.

    ``lines``: text already found; the strip along each is OCR'd again with its own window (D-077), which
    finds a word over bright anatomy that the whole-frame window turns white on white."""
    found = [b for i in sample for b in detect(to8(frames[i], mono1))]
    for a, b in _bands(lines or [], frames.shape[1]):
        for i in sample:
            found += [
                (x0, y0 + a, x1, y1 + a) for x0, y0, x1, y1 in detect(to8(frames[i][a:b], mono1, strip=True))
            ]
    return [b for b in found if not any(_inside(b, k, PAD) for k in keeps or [])]


def count_text(frames: np.ndarray, mono1: bool, sample: list[int], keeps: list[Box] | None = None) -> int:
    return len(_found(frames, mono1, sample, keeps))


def text_remaining(ds: Dataset) -> int:
    """OCR detections left on a written dataset (confident markers excluded). It does not know which areas
    were kept as age/sex (D-076), so QA uses the masking pass's own count (``MaskResult.remaining``)."""
    frames, mono1, sample = _frames(ds)
    return count_text(frames, mono1, sample)


def grey_fill(ds: Dataset, arr: np.ndarray, spp: int) -> int:
    """Mid-grey on screen, so a reviewer can see what was masked (owner, D-075). Greyscale: the window
    centre (exactly mid-grey at the default display) when it lies inside the image's values, else the middle
    of the image's range; MONOCHROME1 and 2 alike. Colour: 128 in every channel."""
    if spp != 1:
        return 128
    lo, hi = int(arr.min()), int(arr.max())
    centre = ds.get("WindowCenter")
    if isinstance(centre, MultiValue):
        centre = centre[0] if len(centre) else None
    try:
        value = round(float(centre)) if centre is not None else None
    except (TypeError, ValueError):
        value = None
    return value if value is not None and lo <= value <= hi else (lo + hi) // 2


def mask_dataset(ds: Dataset) -> MaskResult:
    """Mask burned-in text in place (in memory). Never stores or returns the text itself."""
    frames, mono1, sample = _frames(ds)
    boxes: list[Box] = []
    keeps: list[Box] = []
    for i in sample:
        found, kept = detect_split(to8(frames[i], mono1))
        boxes += found
        keeps += kept
    if not boxes:
        return MaskResult(regions=0, remaining=0, interior=0)
    spp = int(ds.get("SamplesPerPixel", 1) or 1)
    height, width = frames.shape[1], frames.shape[2]
    fill = grey_fill(ds, frames, spp)
    arr = _masked(frames, boxes, keeps, fill)
    for _ in range(EXTRA_PASSES):  # a word the first pass missed shows once its neighbour is masked (D-077)
        more = _found(arr, mono1, sample, keeps, boxes)
        if not more:
            break
        boxes += more
        arr = _masked(frames, boxes, keeps, fill)
    interior = sum(is_interior(b, width, height) for b in boxes)
    remaining = len(_found(arr, mono1, sample, keeps, boxes))
    _store(ds, arr, nframes=len(frames), spp=spp)
    return MaskResult(regions=len(boxes), remaining=remaining, interior=interior)


def _masked(frames: np.ndarray, boxes: list[Box], keeps: list[Box], fill: int) -> np.ndarray:
    """Frames with ``boxes`` masked (each with a small margin) and the ``keeps`` areas put back."""
    arr = np.array(frames, copy=True)
    height, width = arr.shape[1], arr.shape[2]
    for x0, y0, x1, y1 in (widen(b, width, height) for b in boxes):
        arr[:, y0:y1, x0:x1, ...] = fill
    for x0, y0, x1, y1 in keeps:
        arr[:, y0:y1, x0:x1, ...] = frames[:, y0:y1, x0:x1, ...]
    return arr


def _store(ds: Dataset, arr: np.ndarray, nframes: int, spp: int) -> None:
    out = arr if nframes > 1 else arr[0]
    ds.PixelData = np.ascontiguousarray(out).tobytes()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    if spp == 3:
        ds.PhotometricInterpretation = "RGB"  # pydicom decodes YBR to RGB
        ds.PlanarConfiguration = 0
    ds.BitsAllocated = out.dtype.itemsize * 8
