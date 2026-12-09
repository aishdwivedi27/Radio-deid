"""Burned-in text masking and re-OCR verification (SPEC §6.1 A7 v0.4; fixtures T23-T26). TR-QA-05.

Synthetic images only. Pillow's bundled scalable font is used so the pixels are the same on every OS.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pydicom
import pytest
from PIL import Image, ImageDraw, ImageFont
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian

from app.deid.ocr import detect, engine, mask

SAMPLES = Path(__file__).resolve().parents[1] / "fixtures" / "samples"


def _draw(
    width: int, height: int, texts: list[tuple[int, int, int, str]], rotate: bool = False
) -> np.ndarray:
    im = Image.new("L", (width, height))
    d = ImageDraw.Draw(im)
    for x, y, size, t in texts:
        d.text((x, y), t, font=ImageFont.load_default(size=size), fill=255)
    if rotate:
        im = im.rotate(180)
    return np.asarray(im) > 0


def _xray(
    texts: list[tuple[int, int, int, str]], width: int = 2800, height: int = 2300, rotate: bool = False
):  # type: ignore[no-untyped-def]
    yy, xx = np.mgrid[0:height, 0:width]
    base = 800 + 1500 * np.exp(-(((xx - width / 2) / 900) ** 2 + ((yy - height / 2) / 800) ** 2))
    m = _draw(width, height, texts, rotate)
    a = np.where(m, 4095, base).astype(np.uint16)
    x = Dataset()
    x.file_meta = FileMetaDataset()
    x.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    x.Modality, (x.Rows, x.Columns), x.SamplesPerPixel = "CR", a.shape, 1
    x.PhotometricInterpretation, x.BitsAllocated, x.BitsStored, x.HighBit = "MONOCHROME2", 16, 12, 11
    x.PixelRepresentation, x.PixelData = 0, a.tobytes()
    return x, a, m


def test_t23_small_text_on_large_image() -> None:  # T23, TR-QA-05, TR-DEID-07
    x, a, m = _xray([(40, 2250, 11, "PATEL ANANYA 9839001122")])
    r = mask.mask_dataset(x)
    assert r.regions >= 1 and r.verified
    assert (x.pixel_array[m] != a[m]).all()
    assert mask.text_remaining(x) == 0


def test_t24_name_over_anatomy_masked_and_flagged() -> None:  # T24, TR-QA-05, TR-DEID-07
    x, a, m = _xray([(1100, 1100, 40, "SHARMA RAMESH")])
    r = mask.mask_dataset(x)
    assert (x.pixel_array[m] != a[m]).all() and r.interior >= 1


def test_t25_unreadable_text_masked() -> None:  # T25, TR-QA-05
    x, a, m = _xray([(1180, 300, 40, "PATEL ANANYA UHID")], rotate=True)  # upside down: not readable
    r = mask.mask_dataset(x)
    assert r.regions >= 1 and (x.pixel_array[m] != a[m]).all()


def test_t25_low_score_box_always_masked(monkeypatch: pytest.MonkeyPatch) -> None:  # T25
    box = [[10, 10], [60, 10], [60, 30], [10, 30]]
    monkeypatch.setattr(engine, "run", lambda img: [(box, "?", 0.05), (box, "R", 0.4)])
    assert len(detect.detect(np.zeros((100, 100), np.uint8))) == 2


def test_t26_lone_marker_kept() -> None:  # T26, TR-QA-05, TR-DEID-07
    x, _, _ = _xray([(2500, 1900, 70, "R")])
    r = mask.mask_dataset(x)
    assert r.regions == 0 and r.interior == 0


def test_t26_marker_rules() -> None:  # T26
    assert detect.is_kept_marker("R", 0.95) and detect.is_kept_marker("B", 0.9)  # mirrored R read as B
    assert detect.is_kept_marker("PA", 0.85) and not detect.is_kept_marker("PA", 0.5)
    assert not detect.is_kept_marker("RAMESH", 0.99)


def test_merged_mask_has_no_staircase() -> None:  # Phase 0 baseline regression
    blocks = mask.merge_blocks([(0, 50, 400, 80), (0, 95, 330, 125), (0, 140, 380, 170)], gap=30)
    assert blocks == [(0, 50, 400, 170)]
    assert mask.merge_blocks([(0, 0, 10, 10), (500, 0, 510, 10)], gap=10) == [
        (0, 0, 10, 10),
        (500, 0, 510, 10),
    ]


def test_widen_one_line_height() -> None:  # D-077: mask hugs the text, not 3x its width
    assert mask.widen((100, 50, 300, 70), 1000, 1000) == (80, 44, 320, 76)
    assert mask.widen((5, 2, 300, 22), 310, 1000) == (0, 0, 310, 28)  # clipped to the image


def test_chest_cr_small_font_verified() -> None:  # Phase 0 baseline FAIL (10 px font on the chest CR)
    ds = pydicom.dcmread(SAMPLES / "chest_pa_RG1.dcm")
    arr = ds.pixel_array.astype(np.int32)
    lines = ["SHARMA RAMESH KUMAR 58Y/M", "UHID-778812 01/09/2026", "SUNRISE DIAGNOSTICS PUNE"]
    m = _draw(arr.shape[1], arr.shape[0], [(55, 57 + 46 * i, 13, t) for i, t in enumerate(lines)])
    arr[m] = arr.min()  # MONOCHROME1: bright text
    ds.PixelData = arr.astype(ds.pixel_array.dtype).tobytes()
    r = mask.mask_dataset(ds)
    assert r.regions >= 3 and r.verified  # the kept 58Y/M is not counted (D-076)
    grey = round(float(ds.WindowCenter))
    name = _draw(arr.shape[1], arr.shape[0], [(55, 57, 13, "SHARMA RAMESH KUMAR")])
    others = _draw(arr.shape[1], arr.shape[0], [(55, 57 + 46 * i, 13, t) for i, t in enumerate(lines) if i])
    assert (ds.pixel_array[name] == grey).all() and (ds.pixel_array[others] == grey).all()  # grey (D-075)
    age = m & ~name & (np.arange(arr.shape[0])[:, None] < 90)  # the "58Y/M" pixels of line 1
    assert age.any() and (ds.pixel_array[age] == arr.min()).mean() > 0.9  # age/sex kept (D-076)
    label = ds.pixel_array[60:160, :600] == grey  # rows of the label: a full grey row run is the mask
    masked = np.nonzero(label.all(axis=0))[0]
    assert masked.max() < 249 + 60  # text ends at x=249; the mask no longer runs to x=462 (D-077)


def test_grey_fill_window_centre_or_middle() -> None:  # D-075
    x, a, m = _xray([(40, 2250, 11, "PATEL ANANYA 9839001122")])
    r = mask.mask_dataset(x)  # no window: middle of the image's range
    assert r.verified and (x.pixel_array[m] == (int(a.min()) + int(a.max())) // 2).all()
    y = Dataset()
    y.WindowCenter = pydicom.multival.MultiValue(float, [1200.0, 900.0])
    assert mask.grey_fill(y, a[None, ...], 1) == 1200
    y.WindowCenter = 999999  # outside the image's values
    assert mask.grey_fill(y, a[None, ...], 1) == (int(a.min()) + int(a.max())) // 2
    assert mask.grey_fill(y, a[None, ...], 3) == 128


def test_age_sex_tokens() -> None:  # D-076
    for t in ("58Y/M", "58 Y / M", "64 YRS", "F/45Y", "45/F", "58y", "72 YEARS M"):
        assert detect.is_kept_age_sex(t, 0.9), t
    assert not detect.is_kept_age_sex("58Y/M", 0.5)  # read without confidence
    assert not detect.is_kept_age_sex("92Y/F", 0.99)  # 90+: masked like the header cap
    assert not detect.is_kept_age_sex("SHARMA 58Y/M", 0.99)  # not the whole box
    assert detect.age_sex_span("SHARMA RAMESH KUMAR 58Y/M") == (20, 25)
    assert detect.age_sex_span("UHID-778812 01/09/2026") is None
    assert detect.age_sex_span("58Y/M 61Y/F") is None  # two tokens: keep neither


def _line(text: str, x0: int = 100, cw: int = 10) -> np.ndarray:
    """Fake 8-bit frame: one ink block per character (cw px each, 1 px gaps), blank for spaces."""
    f = np.zeros((100, 500), np.uint8)
    for c, ch in enumerate(text):
        if ch != " ":
            f[12:28, x0 + cw * c + 1 : x0 + cw * (c + 1) - 1] = 255
    return f


def test_split_keeps_only_the_token(monkeypatch: pytest.MonkeyPatch) -> None:  # D-076
    text = "SHARMA RAMESH KUMAR 58Y/M"  # 25 characters, 10 px each from x=100; token from character 20
    line = [[100, 10], [350, 10], [350, 30], [100, 30]]
    lone = [[400, 10], [450, 10], [450, 30], [400, 30]]
    monkeypatch.setattr(engine, "run", lambda img: [(line, text, 0.95), (lone, "64 YRS", 0.9)])
    frame = _line(text)
    masks, keeps = detect.detect_split(frame)
    (kx0, ky0, kx1, ky1) = keeps[0]
    assert 289 <= kx0 <= 301 and kx1 == 351  # starts in the blank gap after KUMAR, ends with the line
    assert not frame[:, kx0:kx1][:, : 301 - kx0].any()  # no pixel of KUMAR inside the kept area
    assert masks == [(100, 10, kx0, 31)] and keeps[1] == (400, 10, 451, 31)
    assert detect.detect(frame) == [(100, 10, 351, 31)]  # re-OCR alone: the whole line counts
    monkeypatch.setattr(engine, "run", lambda img: [(line, text, 0.6)])
    assert detect.detect_split(frame) == ([(100, 10, 351, 31)], [])  # read without confidence: all masked
    monkeypatch.setattr(engine, "run", lambda img: [(line, text, 0.95)])
    solid = frame.copy()
    solid[12:28, 100:351] = 255  # no gap between the words: nothing kept
    assert detect.detect_split(solid) == ([(100, 10, 351, 31)], [])


def test_reocr_ignores_the_kept_area_only(monkeypatch: pytest.MonkeyPatch) -> None:  # D-076
    frames = np.zeros((1, 100, 500), np.uint16)
    monkeypatch.setattr(mask, "detect", lambda f: [(300, 12, 340, 28), (10, 60, 90, 80)])
    assert mask.count_text(frames, False, [0], [(297, 10, 351, 31)]) == 1  # the other text still counts
    assert mask.count_text(frames, False, [0]) == 2
