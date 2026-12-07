"""Eligibility screen (SPEC §6.4, §4.1; fixtures T1-T3, T5-T8). TR-ELIG-01..11, TR-COH-05, TR-DEID-04."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from app.deid.eligibility.report_age import age_from_report
from app.deid.eligibility.rules import face_amendment_ref, review_flags, screen
from app.deid.pseudonyms import patient_code
from app.deid.types import DeidError, DeidSettings, ScreenContext
from tests.deid.helpers import make_ds

KEY = b"k" * 32
PID = "DEMO-UHID-7001"
PCODE = patient_code(KEY, PID)
NO_CTX = ScreenContext()


def _screen(report: str | None = None, ctx: ScreenContext = NO_CTX, **kw: Any):  # type: ignore[no-untyped-def]
    kw.setdefault("patient_id", PID)
    return screen([make_ds(**kw)], report, PCODE, ctx)


def test_eligible_adult() -> None:  # TR-ELIG-01
    r = _screen("Chest: normal.", BodyPartExamined="CHEST")
    assert not r.excluded and r.rules_version and r.consent_basis == "waiver"


def test_t1_under_18() -> None:  # T1, TR-ELIG-01
    r = _screen(PatientAge="016Y")
    assert (
        r.reason == "AGE_UNDER_18"
        and r.rule_id == "R06.AGE_UNDER_18"
        and r.evidence == "age 016Y from PatientAge"
    )


def test_t2_age_unknown_goes_to_review() -> None:  # T2 (rules 1.1, D-067), TR-ELIG-01, TR-REV-02
    r = _screen(PatientAge=None, BodyPartExamined="CHEST")
    assert not r.excluded and r.age == ""
    assert review_flags([make_ds(PatientAge=None, patient_id=PID)]) == ["AGE_CHECK"]
    assert review_flags([make_ds(PatientAge="048Y", patient_id=PID)]) == []


def test_age_from_matched_report() -> None:  # rules 1.1 (D-067), TR-ELIG-01
    report = "Name: x\nAge/Sex: 48Y/M\nChest: normal."
    r = _screen(report, PatientAge="000D", BodyPartExamined="CHEST")
    assert not r.excluded and (r.age, r.age_source) == ("048Y", "report")
    assert review_flags([make_ds(PatientAge=None, patient_id=PID)], report) == []
    r = _screen("Age: 16 Yrs\nChest: normal.", PatientAge=None)
    assert r.reason == "AGE_UNDER_18" and r.evidence == "age 016Y from report"
    r = _screen("Age: 30\n", PatientAge="016Y")  # the header wins over the report
    assert r.reason == "AGE_UNDER_18" and r.evidence == "age 016Y from PatientAge"


@pytest.mark.parametrize(
    ("text", "age"),
    [
        ("Age: 48", "048Y"),
        ("AGE : 48 Yrs", "048Y"),
        ("Age/Sex: 48 M", "048Y"),  # a bare M is male, never months
        ("Sex/Age: F/62Y", "062Y"),
        ("Patient 48Y/F", "048Y"),
        ("Age: 3 months", "003M"),
        ("Age: 10 days", "010D"),
        ("Age: 0", ""),
        ("no age here", ""),
        ("\n" * 12 + "Age: 48", ""),  # findings below the details block are never read
        ("Findings: a 3 year old fracture", ""),
    ],
)
def test_report_age_patterns(text: str, age: str) -> None:  # TR-ELIG-01
    assert age_from_report(text) == age


def test_age_from_birth_date() -> None:  # TR-ELIG-01
    r = _screen(PatientAge=None, PatientBirthDate="20100101", StudyDate="20260901")
    assert r.reason == "AGE_UNDER_18" and r.evidence == "age 016Y from PatientBirthDate"


@pytest.mark.parametrize("zero", ["000D", "000W", "000M", "000Y"])
def test_zero_patient_age_is_a_placeholder(zero: str) -> None:  # TR-ELIG-01
    """A scanner that leaves the age unfilled writes 000D; the birth date decides, else AGE_UNKNOWN."""
    r = _screen(PatientAge=zero, PatientBirthDate="19780301", StudyDate="20260901", BodyPartExamined="CHEST")
    assert not r.excluded
    r = _screen(PatientAge=zero, PatientBirthDate="20260825", StudyDate="20260901")
    assert r.reason == "AGE_UNDER_18" and r.evidence == "age 000Y from PatientBirthDate"  # real newborn
    assert not _screen(PatientAge=zero, BodyPartExamined="CHEST").excluded  # unknown: AGE_CHECK at review


def test_birth_date_on_study_date_is_a_placeholder() -> None:  # TR-ELIG-01
    """Some scanners fill PatientBirthDate with the exam date: age 0 is not evidence; the report decides."""
    same = {"PatientAge": "000D", "PatientBirthDate": "20261207", "StudyDate": "20261207"}
    r = _screen("Name: x\nAge/Sex: 48Y/M\nChest: normal.", BodyPartExamined="CHEST", **same)
    assert not r.excluded and (r.age, r.age_source) == ("048Y", "report")
    r = _screen(BodyPartExamined="CHEST", **same)
    assert not r.excluded and r.age == ""  # unknown: AGE_CHECK at review
    assert review_flags([make_ds(patient_id=PID, **same)]) == ["AGE_CHECK"]
    r = _screen("Age: 12\n", **same)
    assert r.reason == "AGE_UNDER_18" and r.evidence == "age 012Y from report"


def test_t3_pelvic_us_report_lmp() -> None:  # T3, TR-ELIG-02
    r = _screen("USG PELVIS. LMP 12 days ago.", modality="US", BodyPartExamined="PELVIS")
    assert r.reason == "OB_PELVIC_US" and r.evidence == "BodyPartExamined contains PELVIS"
    r = _screen("Uterus normal. LMP noted.", modality="US", BodyPartExamined="ABDOMEN")
    assert r.reason == "OB_PELVIC_US" and r.evidence == "report contains LMP"
    assert not _screen("Uterus normal.", modality="CT", BodyPartExamined="ABDOMEN").excluded  # US only


def test_t5_medico_legal() -> None:  # T5, TR-ELIG-04
    r = _screen("MLC No. 445/26. Fracture of radius.")
    assert r.reason == "MEDICO_LEGAL" and r.evidence == "report contains MLC"
    flagged = ScreenContext(flags={PCODE: frozenset({"MEDICO_LEGAL"})})
    assert _screen(ctx=flagged).reason == "MEDICO_LEGAL"


def test_t6_staff_vip_flag_by_patient_code() -> None:  # T6, TR-ELIG-05, TR-ELIG-05
    ctx = ScreenContext(flags={PCODE: frozenset({"STAFF_VIP"})})
    r = _screen(ctx=ctx)
    assert r.reason == "STAFF_VIP" and PID not in repr(ctx)


def test_t7_sensitive_referral() -> None:  # T7, TR-ELIG-06
    r = _screen("Clinical history: RVD positive.")
    assert r.reason == "SENSITIVE_REFERRAL" and r.evidence == "report contains RVD"


@pytest.mark.parametrize(
    ("kw", "evidence_part"),
    [
        ({"modality": "CT", "BodyPartExamined": "FACE"}, "BodyPartExamined contains FACE"),
        ({"modality": "MR", "StudyDescription": "MRI ORBIT"}, "StudyDescription contains ORBIT"),
        ({"modality": "DX", "StudyDescription": "LATERAL CEPHALOGRAM"}, "cephalogram"),
        ({"modality": "PX", "StudyDescription": "LAT SKULL VIEW"}, "lateral dental"),
    ],
)
def test_t8_face_bearing(kw: dict[str, str], evidence_part: str) -> None:  # T8, TR-ELIG-07, TR-DEID-12
    r = _screen(**kw)
    assert r.reason == "FACE_BEARING" and evidence_part in r.evidence


def test_pre_approval_refuses_real_data() -> None:  # TR-COH-05
    r = _screen(InstitutionName="City Hospital")
    assert r.reason == "PRE_APPROVAL_REAL_DATA" and "City" not in r.evidence
    assert _screen(patient_id="UHID-1").reason == "PRE_APPROVAL_REAL_DATA"
    assert not _screen(InstitutionName="City Hospital", ctx=ScreenContext(approval_active=True)).excluded


def test_dates_and_consent() -> None:  # TR-ELIG-09, TR-COH-03
    ctx = ScreenContext(archive_start=dt.date(2026, 1, 1), waiver_cutoff=dt.date(2026, 6, 30))
    assert _screen(ctx=ctx, StudyDate="20251231").reason == "OUT_OF_DATE_RANGE"
    assert _screen(ctx=ctx, StudyDate="20260901").reason == "NO_CONSENT_AFTER_CUTOFF"
    consent = ScreenContext(waiver_cutoff=dt.date(2026, 6, 30), flags={PCODE: frozenset({"CONSENT"})})
    r = _screen(ctx=consent, StudyDate="20260901")
    assert not r.excluded and r.consent_basis == "consent_flag"


def test_precedence_and_other_matches() -> None:  # TR-ELIG-10
    r = _screen("MLC case, RVD positive", PatientAge="015Y")
    assert r.reason == "AGE_UNDER_18"
    assert r.other_matches == ("R08.MEDICO_LEGAL", "R09.SENSITIVE_REFERRAL")


def test_image_only_report_rules_cannot_fire() -> None:  # TR-RPT-05, TR-ELIG-02
    assert not _screen(None, modality="US", BodyPartExamined="ABDOMEN").excluded


def test_evidence_never_holds_identifiers() -> None:  # TR-ELIG-11
    cases = [
        _screen(PatientAge="016Y", name="Kumar^Ravi", PatientBirthDate="20100101"),
        _screen(PatientAge=None, name="Kumar^Ravi"),
        _screen("MLC No. 445/26 Ravi Kumar", name="Kumar^Ravi"),
        _screen(InstitutionName="City Hospital", name="Kumar^Ravi"),
    ]
    for r in cases:
        text = r.evidence + " ".join(r.other_matches)
        for leak in ("Ravi", "Kumar", "7001", "20100101", "445/26", "City"):
            assert leak not in text


def test_date_mode_locked_under_approval() -> None:  # TR-DEID-04
    approved = ScreenContext(approval_active=True)
    with pytest.raises(DeidError):
        DeidSettings(date_mode="year_only", screen=approved)
    assert (
        DeidSettings(date_mode="year_only", screen=approved, ec_amendment_ref="EC-AMD-1").date_mode
        == "year_only"
    )
    assert DeidSettings(date_mode="remove").date_mode == "remove"  # pre-approval (synthetic only)


def test_t4_pregnancy_check_flag() -> None:  # T4 (library part), TR-ELIG-03
    def flags(**kw: Any) -> list[str]:
        return review_flags([make_ds(**kw)])

    assert flags(modality="US", PatientSex="F", PatientAge="030Y", BodyPartExamined="ABDOMEN") == [
        "PREGNANCY_CHECK"
    ]
    assert flags(modality="US", PatientSex="M", PatientAge="030Y", BodyPartExamined="ABDOMEN") == []
    assert flags(modality="US", PatientSex="F", PatientAge="060Y", BodyPartExamined="ABDOMEN") == []
    assert flags(modality="CT", PatientSex="F", PatientAge="030Y", BodyPartExamined="ABDOMEN") == []


def _has(field: str, kw: str, mod: str) -> str:
    return f"{field} contains {kw} (Modality {mod})"


@pytest.mark.parametrize(
    ("kw", "face", "decide"),
    [
        ({"modality": "CT", "BodyPartExamined": "HEAD"}, _has("BodyPartExamined", "HEAD", "CT"), False),
        ({"modality": "MR", "StudyDescription": "BRAIN"}, _has("StudyDescription", "BRAIN", "MR"), False),
        ({"modality": "CT", "StudyDescription": "CT PNS"}, _has("StudyDescription", "PNS", "CT"), False),
        ({"modality": "MR", "StudyDescription": "MRI PNS"}, _has("StudyDescription", "PNS", "MR"), True),
        ({"modality": "MR", "BodyPartExamined": "NECK"}, _has("BodyPartExamined", "NECK", "MR"), True),
        ({"modality": "MR", "StudyDescription": "TMJ"}, _has("StudyDescription", "TMJ", "MR"), True),
        ({"modality": "CT", "BodyPartExamined": "HEAD", "StudyDescription": "CBCT FULL MOUTH"}, "", False),
        ({"modality": "CT", "StudyDescription": "CBCT MAXILLA"}, "", False),
        ({"modality": "DX", "BodyPartExamined": "SKULL"}, "", False),  # 2D X-ray: no face surface to rebuild
        ({"modality": "CT", "BodyPartExamined": "CHEST"}, "", False),
    ],
)
def test_head_ct_mr_not_defaced(kw: dict[str, str], face: str, decide: bool) -> None:  # rules 1.3, D-068
    r = _screen(**kw)
    assert not r.excluded and r.face_in_scan == face and r.centre_decision is decide
    assert r.rules_version == "1.3"


def test_face_amendment_pending() -> None:  # rules 1.3 (D-068): no face release until the EC amends
    assert face_amendment_ref() == "pending"


def test_cbct_allowed() -> None:  # TR-ELIG-07 (owner 7 Dec 2026, D-067: CBCT allowed without defacing)
    assert not _screen(modality="DX", StudyDescription="CBCT IMPLANT PLANNING").excluded
    assert not _screen(modality="DX", StudyDescription="CONE BEAM IMPLANT PLANNING").excluded
