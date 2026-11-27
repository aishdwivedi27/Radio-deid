"""OCR and NER switches, an Admin technical setting (SPEC §2, Phase 6).

Stored in the settings table as ``"true"``/``"false"``. When nothing is stored, the job runner's module
defaults apply (``run.OCR_ENABLED`` / ``run.NER_ENABLED``, both on; tests switch those off for speed). With
OCR off, images that must never be released unmasked (``triage.exclude_without_ocr``: burned-in flag,
secondary captures, the no-OCR modalities) are excluded ``OCR_UNCLEARED`` (SPEC §6.1, X12).
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.store.repos import settings as cfg

OCR = "ocr_enabled"
NER = "ner_enabled"
DEFAULT_OCR = True
DEFAULT_NER = True


def _flag(s: Session, key: str) -> bool | None:
    value = cfg.get(s, key)
    return None if value is None else value == "true"


def stored(s: Session) -> tuple[bool | None, bool | None]:
    """(ocr, ner) as stored, None where the Admin has not set a value."""
    return _flag(s, OCR), _flag(s, NER)


def effective(
    s: Session, ocr_default: bool = DEFAULT_OCR, ner_default: bool = DEFAULT_NER
) -> tuple[bool, bool]:
    ocr, ner = stored(s)
    return (ocr_default if ocr is None else ocr), (ner_default if ner is None else ner)
