"""Review rules on plain data (SPEC §6.3): required checkboxes, approval note, category suggestion.
TR-REV-02, TR-REV-04, TR-REV-05, TR-REV-06; T4, T24 (review part), T31 (review part)."""

from __future__ import annotations

from app.deid.review import category, checks


def _row(modalities: list[str], report: bool = True) -> dict[str, object]:
    return {"modalities": modalities, "report": {"present": report}}


def test_every_record_needs_the_context_box() -> None:
    req = checks.requirements(_row(["CR"]), [])
    assert req.checks == ("no_sensitive_context",) and not req.note_required and not req.full_view_required


def test_ct_and_mr_need_no_face_visible() -> None:
    for m in ("CT", "MR"):
        assert "no_face_visible" in checks.requirements(_row([m]), []).checks
    assert "no_face_visible" not in checks.requirements(_row(["US"]), []).checks


def test_t4_pregnancy_check_flag_needs_the_box_and_a_note() -> None:  # T4
    req = checks.requirements(_row(["US"]), ["PREGNANCY_CHECK"])
    assert "no_pregnancy_visible" in req.checks and req.note_required
    assert checks.missing(req, {"no_sensitive_context": True}, None) == [
        "no_pregnancy_visible",
        "approval_note",
    ]
    ticked = {"no_sensitive_context": True, "no_pregnancy_visible": True}
    assert checks.missing(req, ticked, "  ") == ["approval_note"]
    assert checks.missing(req, ticked, "seen") == []


def test_t24_a7i_needs_pixel_check_note_and_full_view() -> None:  # T24 review part
    req = checks.requirements(_row(["CR"]), ["A7-I"])
    assert req.checks[-1] == "pixels_checked" and req.note_required and req.full_view_required
    assert checks.missing(req, {"no_sensitive_context": True, "pixels_checked": False}, "x") == [
        "pixels_checked"
    ]
    labels = {c["code"]: c["label"] for c in req.as_dict()["required_checks"]}  # type: ignore[union-attr]
    assert labels["pixels_checked"] == "Pixels checked: no identifying text remains"


def test_t31_no_report_flag() -> None:  # T31 review part
    assert checks.no_report(_row(["CR"], report=False)) and not checks.no_report(_row(["CR"]))
    assert checks.NO_REPORT_BANNER == "No report — report-based exclusion rules were not applied."


def test_category_suggestion() -> None:
    assert category.suggest("Undisplaced fracture of the distal radius.") == "FRACTURE"
    assert category.suggest("No fracture seen. Normal study.") == "NORMAL"
    assert (
        category.suggest("Right pleural effusion; small effusion on the left. Nodule noted.")
        == "EFFUSION_FLUID"
    )
    assert category.suggest("Heart size within normal limits.") == "NORMAL"
    assert category.suggest("Clinical details unavailable.") is None
    assert category.suggest(None) is None and category.suggest("") is None
