"""Text boxes to mask (SPEC §6.1 A7). Port of ``reference/deid_prototype/ocr_mask._detect`` / ``_to8``.

Every box the detector finds is masked whatever its recognition score. Recognition confidence is used only
to KEEP a positional marker (R, L, PA, AP, LAT …) or a lone character (a mirrored lead marker) read with
confidence ≥ 0.8, and the patient's age and sex burned into the image (owner, D-076): a box that reads only
an age/sex token (``58Y/M``, ``64 YRS``, ``F``) is kept whole; on a line that also holds other text (the name)
only the token's share of the box is kept. Ages of 90 or more are never kept (the header cap, SPEC §6.1). The
recognised text itself is never stored or returned.
"""

from __future__ import annotations

import re

import numpy as np

from app.deid.ocr import engine

Box = tuple[int, int, int, int]  # x0, y0, x1, y1 (exclusive)

KEEP_TOKENS = frozenset(
    "R L RT LT PA AP LAT LATERAL ERECT SUPINE PRONE UPRIGHT INSP EXP PORTABLE DECUB OBL OBLIQUE "
    "LAO RAO LPO RPO H F A P".split()
)
KEEP_MIN_SCORE = 0.8
MAX_KEPT_AGE = 89  # 90 and over is "90+" in the header; a burned-in 90+ age stays masked
_AGE = r"\d{1,3}\s*(?:Y|YR|YRS|YEARS?)"
_SEX = r"(?:M|F|MALE|FEMALE)"
AGE_SEX = re.compile(
    rf"(?<![A-Z0-9])(?:{_AGE}(?:\s*[/,-]?\s*{_SEX})?|{_SEX}\s*[/,-]\s*{_AGE}|\d{{1,3}}\s*/\s*{_SEX})(?![A-Z0-9])"
)


def to8(frame: np.ndarray, mono1: bool, strip: bool = False) -> np.ndarray:
    """Window a frame to 8 bits for OCR (robust percentiles; MONOCHROME1 inverted so text is bright).

    ``strip``: a text-line strip, windowed to its own darkest-to-brightest text end (D-077), so bright text
    over bright anatomy, which the whole-frame window turns white on white, stays readable."""
    f = frame.astype(np.float32)
    if f.ndim == 3:
        f = f.mean(axis=2)
    if strip:
        lo, hi = (np.min(f), np.percentile(f, 99)) if mono1 else (np.percentile(f, 1), np.max(f))
    else:
        lo, hi = np.percentile(f, 0.5), np.percentile(f, 99.8)
    f = np.clip((f - lo) / max(float(hi - lo), 1e-6), 0, 1) * 255
    if mono1:
        f = 255 - f
    out: np.ndarray = f.astype(np.uint8)
    return out


def is_kept_marker(text: str, score: float) -> bool:
    token = re.sub(r"[^A-Z0-9]", "", text.upper())
    return (token in KEEP_TOKENS or len(token) == 1) and score >= KEEP_MIN_SCORE


def age_sex_span(text: str) -> tuple[int, int] | None:
    """Character span of the one age/sex token in ``text`` (upper-cased), or None (none, several, or 90+)."""
    found = list(AGE_SEX.finditer(text.upper()))
    if len(found) != 1:
        return None
    age = re.search(r"\d{1,3}", found[0].group())
    if age and int(age.group()) > MAX_KEPT_AGE:
        return None
    return found[0].span()


def is_kept_age_sex(text: str, score: float) -> bool:
    """The whole box reads as one age/sex token."""
    token = text.upper().strip()
    whole = AGE_SEX.fullmatch(token) is not None
    return score >= KEEP_MIN_SCORE and whole and age_sex_span(token) is not None


def _box(points: list[list[float]]) -> Box:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return int(min(xs)), int(min(ys)), int(max(xs)) + 1, int(max(ys)) + 1


def detect(frame8: np.ndarray) -> list[Box]:
    """Boxes of all detected text at full resolution, minus confidently read markers and lone age/sex
    tokens (what the re-OCR must not find after masking)."""
    return [
        _box(points)
        for points, text, score in engine.run(np.stack([frame8] * 3, axis=-1))
        if not is_kept_marker(text, score) and not is_kept_age_sex(text, score)
    ]


def detect_split(frame8: np.ndarray) -> tuple[list[Box], list[Box]]:
    """(boxes to mask, areas to keep) for the masking pass (D-076).

    A box holding an age/sex token next to other text is split: the token's share of the box, estimated
    from its character position, is kept; the rest is masked. The re-OCR then checks that only the token
    is readable there; if not, the caller masks everything (``mask_dataset``)."""
    masks: list[Box] = []
    keeps: list[Box] = []
    for points, text, score in engine.run(np.stack([frame8] * 3, axis=-1)):
        if is_kept_marker(text, score):
            continue
        box = _box(points)
        if is_kept_age_sex(text, score):
            keeps.append(box)
            continue
        span = age_sex_span(text) if score >= KEEP_MIN_SCORE else None
        if span is None:
            masks.append(box)
            continue
        keep = _token_area(frame8, box, span, len(text))
        if keep is None:
            masks.append(box)
            continue
        x0, y0, x1, y1 = box
        keeps.append(keep)
        masks += [b for b in ((x0, y0, keep[0], y1), (keep[2], y0, x1, y1)) if b[2] - b[0] > 1]
    return masks, keeps


def _token_area(frame8: np.ndarray, box: Box, span: tuple[int, int], n: int) -> Box | None:
    """The token's columns inside ``box``: each edge next to other text is moved to the middle of the blank
    gap between words nearest to its estimated place (within one character); None if there is no such gap,
    so no pixel of a neighbouring word is ever kept."""
    x0, y0, x1, y1 = box
    patch = frame8[y0:y1, x0:x1].astype(np.int16)
    ink = patch > (int(np.percentile(patch, 10)) + int(patch.max())) // 2  # halfway, background to text
    blank = ~ink.any(axis=0)
    char = max((x1 - x0) // max(n, 1), 1)
    edges = []
    for index, at_end in ((span[0], 0), (span[1], n)):
        guess = (x1 - x0) * index // max(n, 1)
        if index == at_end:
            edges.append(0 if index == 0 else x1 - x0)
            continue
        near = [c for c in range(max(0, guess - char), min(x1 - x0, guess + char + 1)) if blank[c]]
        if not near:
            return None
        run = [c for c in near if abs(c - guess) == min(abs(c - guess) for c in near)][0]
        lo = hi = run
        while lo > 0 and blank[lo - 1]:
            lo -= 1
        while hi < len(blank) - 1 and blank[hi + 1]:
            hi += 1
        edges.append((lo + hi + 1) // 2)
    if edges[1] - edges[0] < char:
        return None
    return x0 + edges[0], y0, x0 + edges[1], y1
