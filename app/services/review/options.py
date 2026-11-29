"""What the review screens offer: reject and exclude reasons, finding categories (SPEC §6.3). TR-REV-01..03.

The codes are the ones ``decide`` accepts; the labels are for the screen only. Finding categories come from
``docs/schemas/finding_categories.json`` (never a second copy).
"""

from __future__ import annotations

from typing import Any

from app.auth.errors import Actor
from app.deid.schemas import load_finding_categories
from app.services.auth import access
from app.services.context import ServiceContext
from app.services.review.decide import EXCLUDE_REASONS, REJECT_REASONS

REJECT_LABELS = {
    "burned_in_text_visible": "Burned-in text still visible",
    "identifier_in_report": "Identifier left in the report",
    "wrong_report_matched": "Wrong report matched",
    "image_quality": "Image quality",
    "non_diagnostic": "Not diagnostic",
    "other": "Other (note required)",
}
EXCLUDE_LABELS = {
    "MEDICO_LEGAL": "Medico-legal case",
    "SENSITIVE_REFERRAL": "Sensitive referral",
    "STAFF_VIP_RECOGNISED": "Staff member or VIP recognised",
    "PREGNANCY_VISIBLE": "Pregnancy visible",
    "FACE_VISIBLE": "Face visible",
    "OTHER": "Other (note required)",
}


def review_options(ctx: ServiceContext, actor: Actor) -> dict[str, Any]:
    access.check(ctx, actor, "pending.view", "pending.options")
    cats = load_finding_categories()["categories"]
    return {
        "reject_reasons": [{"code": c, "label": REJECT_LABELS.get(c, c)} for c in REJECT_REASONS],
        "exclude_reasons": [{"code": c, "label": EXCLUDE_LABELS.get(c, c)} for c in EXCLUDE_REASONS],
        "finding_categories": [{"code": str(c["code"]), "label": str(c["label"])} for c in cats],
    }
