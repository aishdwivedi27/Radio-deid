"""Release package, catalogue and crash recovery (SPEC §5.1, §13.4, §13.5). TR-REL-01..03, TR-CAT-01..02,
TR-SGS-04, TR-REL-NF-01; T15 (catalogue part).

The zip holds only the selected records; every checksum verifies; ``manifest.json`` is schema-valid; the
CSV and JSONL rows are byte-identical to the output files; a crash while packaging leaves no package and
the release is reconciled to ``failed``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from typing import Any

import pytest

from app.deid.release import manifest as mf
from app.services.records.reconcile import reconcile
from app.services.release.create import create_release
from app.services.release.inputs import ReleaseRequest
from app.services.release.query import get_release, list_releases, zip_path
from app.store.models.release import Release
from app.store.output import package as store_package
from tests.release.conftest import REVIEWER, Cohort


def _zip(c: Cohort, release_id: str) -> zipfile.ZipFile:
    return zipfile.ZipFile(zip_path(c.ctx, REVIEWER, release_id))


def test_zip_holds_only_selected_records_and_checksums_verify(cohort: Cohort) -> None:  # TR-REL-01..03
    out = create_release(cohort.ctx, REVIEWER, ReleaseRequest("release", "LAB-01", filter={"modality": "CR"}))
    rid = out["release_id"]
    folder = cohort.ctx.paths.releases_dir / rid
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        [f"{rid}.zip", f"{rid}.zip.sha256", "manifest.json", "gate_report.json"]
    )
    zdata = (folder / f"{rid}.zip").read_bytes()
    assert hashlib.sha256(zdata).hexdigest() == out["zip_sha256"]
    assert (folder / f"{rid}.zip.sha256").read_text() == f"{out['zip_sha256']}  {rid}.zip\n"
    selected = {r["record_id"] for r in get_release(cohort.ctx, REVIEWER, rid)["records"]}
    assert len(selected) == 52  # CR CHEST; the 4 CR HAND are withheld, MR is outside the filter
    with _zip(cohort, rid) as z:
        names = set(z.namelist())
        in_zip = {n.split("/")[1] for n in names if n.startswith("records/")}
        assert in_zip == selected
        for line in z.read("MANIFEST.sha256").decode().splitlines():
            digest, name = line.split("  ", 1)
            assert hashlib.sha256(z.read(name)).hexdigest() == digest, name
        manifest = json.loads(z.read("manifest.json"))
        mf.validate(manifest)  # schema-valid
        for f in manifest["files"]:
            assert hashlib.sha256(z.read(f["path"])).hexdigest() == f["sha256"]
        assert {"evidence/ledger.csv", "evidence/qa_report.csv", "evidence/review_sheet.csv"} <= names
        _rows_match_output(cohort, z, selected)
        ledger = list(csv.DictReader(io.StringIO(z.read("evidence/ledger.csv").decode())))
        assert {r["record_id"] for r in ledger} == selected
        for r in ledger:
            dcm = z.read(f"records/{r['record_id']}/{r['image_id']}.dcm")
            assert hashlib.sha256(dcm).hexdigest() == r["sha256"]
    assert json.loads((folder / "manifest.json").read_bytes()) == manifest
    assert manifest["counts"]["records"] == 52 and manifest["cohort_filter"] == {"modality": "CR"}
    assert manifest["consent_basis_counts"] == {"waiver": 52, "consent_flag": 0}


def _rows_match_output(c: Cohort, z: zipfile.ZipFile, selected: set[str]) -> None:
    for name in ("records.jsonl", "images.jsonl"):
        out_lines = c.ctx.paths.output_file(name).read_bytes().splitlines(keepends=True)
        pkg_lines = z.read(name).splitlines(keepends=True)
        assert {json.loads(x)["record_id"] for x in pkg_lines} == selected
        assert set(pkg_lines) <= set(out_lines)  # byte-identical lines
    for name in ("records.csv", "images.csv"):
        out_lines = c.ctx.paths.output_file(name).read_bytes().splitlines(keepends=True)
        pkg_lines = z.read(name).splitlines(keepends=True)
        assert pkg_lines[0] == out_lines[0]  # same header, same column order
        assert set(pkg_lines[1:]) <= set(out_lines[1:])
        assert len(pkg_lines) - 1 == len(z.read(name.replace(".csv", ".jsonl")).splitlines())


def test_package_carries_no_original_identifiers(cohort: Cohort) -> None:  # non-negotiable 1
    out = create_release(cohort.ctx, REVIEWER, ReleaseRequest("release", "LAB-01"))
    originals = [b"Rao^Kiran", b"Rao", b"Kiran", b"SYNTHETIC-DEMO"]
    originals += [p.encode() for g in cohort.patients.values() for p in g]
    originals += [f"ACC-{p}".encode() for g in cohort.patients.values() for p in g]
    with _zip(cohort, out["release_id"]) as z:
        for name in z.namelist():
            data = z.read(name)
            for o in originals:
                assert o not in data, (name, o)


def test_t15_catalogue_shows_small_cells_as_below_k(cohort: Cohort) -> None:  # T15, TR-CAT-01..02
    out = create_release(cohort.ctx, REVIEWER, ReleaseRequest("catalogue", "LAB-01"))
    m = out["manifest"]
    assert m["export_type"] == "catalogue" and m["small_group_suppressed_count"] == 1
    with _zip(cohort, out["release_id"]) as z:
        assert sorted(z.namelist()) == [
            "MANIFEST.sha256",
            "catalogue.csv",
            "gate_report.json",
            "manifest.json",
        ]
        text = z.read("catalogue.csv").decode()
    rows = list(csv.DictReader(io.StringIO(text)))
    hand = [r for r in rows if r["body_part"] == "HAND"]
    assert hand and all(r[c] == "<5" for r in hand for c in ("patients", "records", "images"))
    chest = next(r for r in rows if r["body_part"] == "CHEST")
    assert chest["patients"] == "52"
    assert "S" not in {c[:1] for r in rows for c in r.values() if len(c) == 13}  # no record IDs
    assert get_release(cohort.ctx, REVIEWER, out["release_id"])["records"] == []
    gate = {g["check"]: g["result"] for g in m["gate"]}
    assert gate["G4"] == gate["G5"] == gate["G6"] == "n/a" and gate["G11"] == "pass"
    assert gate["G2"] == gate["G3"] == "n/a"  # CR-02: opt-out kept by the centre


def test_catalogue_to_marketplace_licensee_passes_g11(cohort: Cohort) -> None:  # TR-GATE-11
    out = create_release(cohort.ctx, REVIEWER, ReleaseRequest("catalogue", "MKT-01"))
    assert out["manifest"]["channel"] == "marketplace"


def test_crash_while_packaging_is_reconciled_to_failed(cohort: Cohort, monkeypatch: Any) -> None:
    real_zip = store_package.write_zip

    def crash(*a: Any, **kw: Any) -> None:
        raise KeyboardInterrupt("power cut")  # not an Exception: the failure handler does not run

    monkeypatch.setattr(store_package, "write_zip", crash)
    with pytest.raises(KeyboardInterrupt):
        create_release(cohort.ctx, REVIEWER, ReleaseRequest("release", "LAB-01"))
    [item] = list_releases(cohort.ctx, REVIEWER)
    assert item["state"] == "packaging"
    assert (cohort.ctx.paths.release_tmp / item["release_id"]).exists()
    monkeypatch.setattr(store_package, "write_zip", real_zip)
    report = reconcile(cohort.ctx)
    assert report.releases_failed == 1
    [item] = list_releases(cohort.ctx, REVIEWER)
    assert item["state"] == "failed" and item["failure"]
    assert not (cohort.ctx.paths.release_tmp / item["release_id"]).exists()
    assert not (cohort.ctx.paths.releases_dir / item["release_id"]).exists()
    with pytest.raises(Exception) as exc:
        zip_path(cohort.ctx, REVIEWER, item["release_id"])
    assert getattr(exc.value, "status", None) == 404
    assert reconcile(cohort.ctx).releases_failed == 0  # once only


def test_packaging_error_marks_failed_at_once(cohort: Cohort, monkeypatch: Any) -> None:
    def disk_full(*a: Any, **kw: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(store_package, "write_zip", disk_full)
    with pytest.raises(OSError):
        create_release(cohort.ctx, REVIEWER, ReleaseRequest("release", "LAB-01"))
    with cohort.ctx.db.session() as s:
        [row] = s.query(Release).all()
        assert row.state == "failed"
    assert not (cohort.ctx.paths.release_tmp / row.id).exists()


def test_annotator_gets_catalogue_and_release_reid_tester_neither(cohort: Cohort) -> None:  # D-048, D-049
    from app.auth.errors import AppError
    from app.services.governance import licensees
    from tests.release.conftest import CUSTODIAN, licensee

    licensees.create_licensee(
        cohort.ctx, CUSTODIAN, "RAD-01", licensee(type="annotator", ec_notified_date=None)
    )
    cat_out = create_release(cohort.ctx, REVIEWER, ReleaseRequest("catalogue", "RAD-01"))
    assert cat_out["manifest"]["export_type"] == "catalogue"
    rel_out = create_release(cohort.ctx, REVIEWER, ReleaseRequest("release", "RAD-01"))
    assert rel_out["manifest"]["channel"] == "internal_annotation"
    gate = {g["check"]: g["result"] for g in rel_out["manifest"]["gate"]}
    assert gate["G4"] == gate["G6"] == "pass" and gate["G5"] == "n/a"
    with _zip(cohort, rel_out["release_id"]) as z:
        assert any(n.endswith(".dcm") for n in z.namelist())  # the scans, for annotation
    with pytest.raises(AppError) as exc:
        create_release(cohort.ctx, REVIEWER, ReleaseRequest("catalogue", "RED-01"))
    assert exc.value.code == "gate_failed" and "G11" in exc.value.message
