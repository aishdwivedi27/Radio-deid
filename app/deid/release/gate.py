"""Release gate G1-G11 (SPEC §13.3, §13.5, §13.7). TR-GATE-01..11, TR-REID-01, TR-LIC-04.

``evaluate`` takes plain facts gathered by the service and returns one result per check: ``pass``,
``fail`` (with the reason) or ``n/a`` when the check does not apply to the export type or licensee type.
There is no parameter that skips a check: a release is packaged only when no result is ``fail``.

Applicability: a release runs G1-G11 (G4 and G6 for licensee and annotator types, G5 for type licensee);
a re-identification sample runs G1, G3, G7, G8, G9, G10 (SPEC §13.7); a catalogue runs G1, G2, G3, G7,
G8 (met by ``<k`` cells), G9, G10 and G11 (type licensee or annotator, any channel).

CR-02 (D-065): an approval recorded by attestation stores only its reference and date, so G1 checks that
it is active, G2 (opt-out notice and window) and the G9 cap are ``n/a`` and G3 (OPT_OUT list) is always
``n/a``: opt-out, expiry and legal opinion are the centre's responsibility outside the app. An approval
recorded before CR-02 keeps its expiry, legal opinion, notice and cap, and G1, G2 and G9 still check them.

D-068 (rules 1.3): head-region CT/MR is not defaced; such a record (``qa.face_in_scan``) is inside the
approved cohort only when the approval lists the rules file's face ``ec_amendment_ref``, so G9 fails while
that reference is "pending" or not recorded.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field

CHECKS = ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11")
APPLIES = {
    "release": frozenset(CHECKS),
    "reid_sample": frozenset({"G1", "G3", "G7", "G8", "G9", "G10"}),
    "catalogue": frozenset({"G1", "G2", "G3", "G7", "G8", "G9", "G10", "G11"}),
}
EXPORT_TYPES = tuple(APPLIES)
REID_MIN, REID_MAX = 50, 100


@dataclass(frozen=True)
class ApprovalFacts:
    active: bool = False
    attested: bool = False  # CR-02: recorded by attestation; the fields below are then not stored
    expiry: dt.date | None = None
    legal_opinion: bool = False
    notice_start: dt.date | None = None
    optout_window_days: int = 0
    cohort_refs: frozenset[str] = frozenset()
    cap: int | None = None  # None: no cap stored (attested approval)
    cap_unit: str = "studies"


@dataclass(frozen=True)
class LicenseeFacts:
    id: str
    type: str
    channel: str
    dac_ref: str | None = None
    dac_date: dt.date | None = None
    licence_start: dt.date | None = None
    licence_expiry: dt.date | None = None
    ec_notified: dt.date | None = None
    first_release: bool = True


@dataclass(frozen=True)
class GateInput:
    export_type: str
    today: dt.date
    approval: ApprovalFacts
    licensee: LicenseeFacts
    k: int = 5
    modalities: frozenset[str] = frozenset()
    passed_reid: frozenset[str] = frozenset()
    n_final: int = 0
    smallest_group: int | None = None
    flagged_in_set: int = 0  # withdrawn, excluded or flagged records still in the set (must be 0)
    outside_cohort: int = 0
    face_unapproved: int = 0  # face-in-scan records while the face ec_amendment_ref is not approved (D-068)
    cohort_used: int = 0
    qa_failed: int = 0


@dataclass(frozen=True)
class GateResult:
    check: str
    result: str  # pass | fail | n/a
    reason: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"check": self.check, "result": self.result, "reason": self.reason}


@dataclass
class GateReport:
    export_type: str
    results: list[GateResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.result != "fail" for r in self.results)

    def failed(self) -> list[str]:
        return [r.check for r in self.results if r.result == "fail"]

    def as_list(self) -> list[dict[str, str]]:
        return [r.as_dict() for r in self.results]


Outcome = tuple[bool, str]


def _g1(i: GateInput) -> Outcome:
    a = i.approval
    if not a.active:
        return False, "no active ethics approval (pre-approval mode)"
    if a.attested:
        return True, "approval attested by the Custodian; letter, expiry and legal opinion held by the centre"
    if a.expiry is None or a.expiry < i.today:
        return False, "ethics approval expired"
    if not a.legal_opinion:
        return False, "legal opinion not recorded"
    return True, "approval active; legal opinion recorded"


NOT_IN_APP = "handled by the centre outside the app (CR-02)"


def _g2(i: GateInput) -> Outcome | None:
    a = i.approval
    if a.attested:
        return None  # n/a: opt-out notice and window
    if a.notice_start is None:
        return False, "no notice start date"
    opens = a.notice_start + dt.timedelta(days=a.optout_window_days)
    if i.today < opens:
        return False, f"opt-out window open until {opens.isoformat()}"
    return True, f"opt-out window ended {opens.isoformat()}"


def _g3(i: GateInput) -> Outcome | None:
    return None  # n/a: the OPT_OUT list is not imported into the app (CR-02)


def _g4(i: GateInput) -> Outcome:
    lic = i.licensee
    if not lic.dac_ref or lic.dac_date is None:
        return False, "licensee has no DAC approval reference and date"
    if lic.licence_expiry is None:
        return False, "licensee has no licence expiry date"
    if lic.licence_expiry < i.today:
        return False, "licence expired"
    if lic.licence_start is not None and lic.licence_start > i.today:
        return False, "licence not started"
    return True, "DAC approval recorded; licence valid"


def _g5(i: GateInput) -> Outcome:
    lic = i.licensee
    if not lic.first_release:
        return True, "not the first release to this licensee"
    if lic.ec_notified is None:
        return False, "first release to this licensee: EC notified date not recorded"
    if lic.ec_notified > i.today:
        return False, "first release to this licensee: EC notified date is in the future"
    return True, "first release: EC notified"


def _g6(i: GateInput) -> Outcome:
    missing = sorted(i.modalities - i.passed_reid)
    if missing:
        return False, f"no passed re-identification test for {', '.join(missing)}"
    return True, "every modality has a passed re-identification test"


def _g7(i: GateInput) -> Outcome:
    if i.flagged_in_set:
        return False, f"{i.flagged_in_set} withdrawn, excluded or flagged record(s) in the set"
    return True, "flags re-applied; none in the set"


def _g8(i: GateInput) -> Outcome:
    minimum = REID_MIN if i.export_type == "reid_sample" else 1
    if i.n_final < minimum:
        return False, f"nothing to release: {i.n_final} record(s) left, {minimum} needed"
    if i.export_type == "catalogue":
        return True, f"cells with fewer than {i.k} patients shown as <{i.k}"
    if i.smallest_group is None or i.smallest_group < i.k:
        return False, f"a group has fewer than {i.k} patients"
    return True, f"no group below k={i.k}"


def _g9(i: GateInput) -> Outcome:
    if i.outside_cohort:
        return False, f"{i.outside_cohort} record(s) outside the approved cohort"
    if i.face_unapproved:
        return False, (
            f"{i.face_unapproved} head CT/MR record(s) not defaced: the approval does not list the "
            "face ec_amendment_ref (rules 1.3)"
        )
    if i.approval.cap is None:
        return True, "inside the approved cohort (no cap stored, CR-02)"
    if i.cohort_used > i.approval.cap:
        return False, f"cohort count {i.cohort_used} exceeds the cap {i.approval.cap} {i.approval.cap_unit}"
    return True, "inside the approved cohort and cap"


def _g10(i: GateInput) -> Outcome:
    if i.qa_failed:
        return False, f"{i.qa_failed} record(s) without A1-A7, C1-C8 pass and approval"
    return True, "every record passed A1-A7 and C1-C8 and was approved"


def _g11(i: GateInput) -> Outcome:
    lic = i.licensee
    if i.export_type == "catalogue":
        if lic.type not in ("licensee", "annotator"):  # D-049: annotators may see what exists
            return False, "a catalogue goes to a licensee of type licensee or annotator"
        return True, "catalogue"
    if lic.channel == "marketplace":
        return False, "marketplace channel: catalogue only"
    if lic.type not in ("licensee", "annotator"):
        return False, f"a release cannot go to a licensee of type {lic.type}"
    return True, f"release on channel {lic.channel}"


RULES: dict[str, Callable[[GateInput], Outcome | None]] = {  # None: n/a, handled outside the app
    "G1": _g1, "G2": _g2, "G3": _g3, "G4": _g4, "G5": _g5, "G6": _g6,
    "G7": _g7, "G8": _g8, "G9": _g9, "G10": _g10, "G11": _g11,
}  # fmt: skip


def _applies(check: str, i: GateInput) -> bool:
    if check not in APPLIES[i.export_type]:
        return False
    if i.export_type == "release" and check in ("G4", "G6"):
        return i.licensee.type in ("licensee", "annotator")
    if i.export_type == "release" and check == "G5":
        return i.licensee.type == "licensee"
    return True


def evaluate(i: GateInput) -> GateReport:
    if i.export_type not in APPLIES:
        raise ValueError("export_type must be release, reid_sample or catalogue")
    report = GateReport(i.export_type)
    for check in CHECKS:
        if not _applies(check, i):
            report.results.append(GateResult(check, "n/a", "does not apply to this export"))
            continue
        outcome = RULES[check](i)
        if outcome is None:
            report.results.append(GateResult(check, "n/a", NOT_IN_APP))
            continue
        ok, reason = outcome
        report.results.append(GateResult(check, "pass" if ok else "fail", reason))
    return report
