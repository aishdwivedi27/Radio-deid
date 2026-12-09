"""Mask burned-in text and verify by re-OCR (SPEC §6.1 A7, v0.4). TR-QA-05.

Port of ``reference/deid_prototype/ocr_mask.mask_dataset``:
- full-resolution OCR for both passes;
- every detected box masked, widened along its text line (one line-height each side, ¼ line-height
  vertically; D-077) to cover the spacing around the text; a word the detector missed next to it shows
  once its neighbour is masked, so the masked frames are OCR'd again (up to two extra passes) and new
  boxes are added to the mask;
- a box centred inside the image area (beyond the outer 12% border on every side) raises review flag A7-I;
- cine: first, middle and last frames OCR'd, the union masked on every frame;
- masks on neighbouring lines merged into one block (no staircase outline for the detector to read);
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
PAD = 6
EXTRA_PASSES = 2  # OCR again after masking; new boxes are added to the mask (D-077)


@dataclass(frozen=True)
class MaskResult:
    regions: int  # boxes masked
    remaining: int  # boxes found by the re-OCR after masking
    interior: int  # masked boxes inside the image area (A7-I)

    @property
    def verified(self) -> bool:
        return self.remaining == 0


def widen(box: Box, width: int, height: int, pad: int = PAD) -> Box:
    """One line-height each side along the line, ¼ line-height (at least ``pad``) above and below (D-077).
    The earlier own-width-plus-two-line-heights stretch made the mask about six times the text area."""
    x0, y0, x1, y1 = box
    bh = y1 - y0
    ext = bh
    vpad = max(pad, int(0.25 * bh))
    return max(0, x0 - ext), max(0, y0 - vpad), min(width, x1 + ext), min(height, y1 + vpad)


def _touch(a: Box, b: Box, gap: int) -> bool:
    overlap_x = a[0] < b[2] and b[0] < a[2]
    near_y = a[1] - gap < b[3] and b[1] - gap < a[3]
    return overlap_x and near_y


def merge_blocks(rects: list[Box], gap: int) -> list[Box]:
    """Join masks of neighbouring text lines into one solid block.

    Separate bars of different lengths form a staircase whose ends the detector reads as a glyph, so the
    re-OCR "found text" on a fully masked label (the Phase 0 chest-CR baseline failure). One rectangle has
    no such outline and also covers the gaps between lines.
    """
    blocks = list(rects)
    merged = True
    while merged:
        merged = False
        for i in range(len(blocks)):
            for j in range(i + 1, len(blocks)):
                if _touch(blocks[i], blocks[j], gap):
                    a, b = blocks[i], blocks.pop(j)
                    blocks[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                    merged = True
                    break
            if merged:
                break
    return blocks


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


def _found(frames: np.ndarray, mono1: bool, sample: list[int], keeps: list[Box] | None = None) -> list[Box]:
    """Text boxes the OCR finds, except those lying inside a kept age/sex area (D-076): the first pass read
    that area confidently as the token; read alone, a small token is often misread."""
    found = [b for i in sample for b in detect(to8(frames[i], mono1))]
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
        more = _found(arr, mono1, sample, keeps)
        if not more:
            break
        boxes += more
        arr = _masked(frames, boxes, keeps, fill)
    interior = sum(is_interior(b, width, height) for b in boxes)
    remaining = len(_found(arr, mono1, sample, keeps))
    _store(ds, arr, nframes=len(frames), spp=spp)
    return MaskResult(regions=len(boxes), remaining=remaining, interior=interior)


def _masked(frames: np.ndarray, boxes: list[Box], keeps: list[Box], fill: int) -> np.ndarray:
    """Frames with ``boxes`` masked (widened, merged) and the ``keeps`` areas put back as they were."""
    arr = np.array(frames, copy=True)
    height, width = arr.shape[1], arr.shape[2]
    gap = max(b[3] - b[1] for b in boxes)  # up to one line height between lines
    for x0, y0, x1, y1 in merge_blocks([widen(b, width, height) for b in boxes], gap):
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
