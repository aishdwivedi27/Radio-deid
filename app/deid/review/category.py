"""Finding-category suggestion from the redacted report text (SPEC §6.3). TR-REV-04, TR-REV-06.

A suggestion only: the reviewer submits the category. Keywords come from ``prefill_keywords`` in
``docs/schemas/finding_categories.json``. A keyword right after a negation ("no fracture") does not count.
The category with the most hits wins; ties go to the order of ``categories``. No report → no suggestion.
"""

from __future__ import annotations

import re

from app.deid.schemas import load_finding_categories

_NEGATION = re.compile(r"\b(?:no|nil|not|without|negative for)\s+(?:\w+\s+){0,2}$", re.IGNORECASE)


def _hits(text: str, keyword: str) -> int:
    n = 0
    for m in re.finditer(rf"(?<![A-Za-z0-9]){re.escape(keyword)}(?![A-Za-z0-9])", text, re.IGNORECASE):
        if not _NEGATION.search(text[max(0, m.start() - 40) : m.start()]):
            n += 1
    return n


def suggest(report_text: str | None) -> str | None:
    if not report_text or not report_text.strip():
        return None
    data = load_finding_categories()
    order = [str(c["code"]) for c in data["categories"]]
    scores = {
        code: sum(_hits(report_text, k) for k in words)
        for code, words in data.get("prefill_keywords", {}).items()
    }
    best = [c for c in order if scores.get(c, 0) > 0]
    if not best:
        return None
    return max(best, key=lambda c: (scores[c], -order.index(c)))
