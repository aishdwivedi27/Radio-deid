"""One OCR engine and one NER analyzer per worker process (Phase 7 performance). TR-PERF-01.

Loading RapidOCR takes about 0.6 s and Presidio/spaCy about 1.2 s on the development PC
(``tools/bench.py``); every image and report after the first must reuse the loaded models.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from app.deid.ocr import engine
from app.deid.report import ner


class _FakeOcr:
    made = 0

    def __init__(self, **_kw: Any) -> None:
        type(self).made += 1

    def __call__(self, _image: np.ndarray, **_kw: Any) -> tuple[list[Any], list[float]]:
        return [], [0.0, 0.0, 0.0]


def test_one_rapidocr_instance_per_process(monkeypatch: pytest.MonkeyPatch) -> None:  # TR-PERF-01
    _FakeOcr.made = 0
    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", SimpleNamespace(RapidOCR=_FakeOcr))
    monkeypatch.setattr(engine, "_engine", None)
    monkeypatch.setattr(engine, "_doc_engine", None)
    img = np.zeros((8, 8, 3), dtype=np.uint8)
    for _ in range(5):
        engine.run(img)
    first = engine._engine  # noqa: SLF001
    for _ in range(3):
        engine.run_document(img)
    engine.run(img)
    assert engine._engine is first  # noqa: SLF001
    assert _FakeOcr.made == 2  # one masking engine, one report-page engine; never one per image


def test_one_ner_analyzer_per_process(monkeypatch: pytest.MonkeyPatch) -> None:  # TR-PERF-01
    sentinel = object()
    monkeypatch.setattr(ner, "_engine", sentinel)
    assert ner._load() is sentinel  # noqa: SLF001
    assert ner._load() is sentinel  # noqa: SLF001
