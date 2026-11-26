"""Build a release package (SPEC §5.1, §13.4, §13.5). TR-REL-01..03, TR-CAT-01.

Release / re-identification sample, ``<release_id>.zip`` holds:
- ``records/<rid>/…``: the finalised record folders as they are;
- ``records.jsonl``, ``images.jsonl``: the exact lines of the output files for the selected versions;
  ``records.csv``, ``images.csv``: header + the same rows flattened exactly as the appenders write them;
- ``gate_report.json``, ``manifest.json`` (schema-validated, with ``files[]`` and their SHA-256);
- ``evidence/ledger.csv`` (SHA-256 of every packaged image), ``evidence/qa_report.csv``,
  ``evidence/review_sheet.csv`` (reviewer, time, checkboxes, flags; approval notes are free text and left
  out);
- ``MANIFEST.sha256``: every other member, ``sha256sum -c`` format.
A catalogue holds ``catalogue.csv``, ``gate_report.json``, ``manifest.json`` and ``MANIFEST.sha256`` only.
``output/releases/<release_id>/`` gets the zip, ``<release_id>.zip.sha256``, ``manifest.json`` and
``gate_report.json``. Everything is built under ``app_data/work/release_tmp`` and moved when complete.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from app.deid.record.canonical import json_line
from app.deid.record.columns import IMAGE_COLUMNS, RECORD_COLUMNS
from app.deid.record.flatten import image_csv, record_csv
from app.deid.release import catalogue as cat
from app.deid.release import manifest as mf
from app.services.context import ServiceContext
from app.services.records.downloads import acknowledged_size
from app.store.output import package as out
from app.store.output.csv_writer import encode_row

Row = Mapping[str, Any]


def _lines(ctx: ServiceContext, name: str) -> list[bytes]:
    path = ctx.paths.output_file(name)
    if not path.exists():
        return []
    with path.open("rb") as fh:
        data = fh.read(acknowledged_size(ctx, path))
    return [line for line in data.split(b"\n") if line]


def _csv(columns: Sequence[str], rows: Sequence[Row], flat: Callable[[Row], list[str]]) -> bytes:
    return b"".join([encode_row(columns) + b"\n", *(encode_row(flat(r)) + b"\n" for r in rows)])


def _record_lines(ctx: ServiceContext, rows: Sequence[Row]) -> list[tuple[bytes, dict[str, Any]]]:
    wanted = {(r["record_id"], r["record_version"]) for r in rows}
    picked = []
    for raw in _lines(ctx, "records.jsonl"):
        row = json.loads(raw)
        if (row["record_id"], row["record_version"]) in wanted:
            picked.append((raw, row))
    return picked


def _image_lines(ctx: ServiceContext, rows: Sequence[Row]) -> list[tuple[bytes, dict[str, Any]]]:
    """The newest line of every image of each selected version, in file order."""
    ids = {r["record_id"]: (set(r["image_ids"]), r["record_version"]) for r in rows}
    best: dict[str, tuple[int, bytes, dict[str, Any]]] = {}
    for n, raw in enumerate(_lines(ctx, "images.jsonl")):
        img = json.loads(raw)
        want = ids.get(img["record_id"])
        if want is None or img["image_id"] not in want[0] or img["record_version"] > want[1]:
            continue
        prev = best.get(img["image_id"])
        if prev is None or img["record_version"] >= prev[2]["record_version"]:
            best[img["image_id"]] = (n, raw, img)
    return [(raw, img) for _, raw, img in sorted(best.values(), key=lambda t: t[0])]


def _table(header: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _evidence(root: Path, rows: Sequence[Row], sheet: Sequence[Sequence[Any]]) -> list[str]:
    ledger = []
    for r in rows:
        for iid in r["image_ids"]:
            ledger.append(
                (r["record_id"], iid, mf.sha256_file(root / "records" / r["record_id"] / f"{iid}.dcm"))
            )
    qa = [
        (
            r["record_id"],
            r["record_version"],
            ";".join(f"{k}={v}" for k, v in sorted(r["qa"]["auto_checks"].items())),
            ";".join(f"{k}={v}" for k, v in sorted(r["qa"]["consistency_checks"].items())),
            "pass",  # C1-C8 re-run on the folder at gate time (G10)
        )
        for r in rows
    ]
    files = {
        "evidence/ledger.csv": _table(("record_id", "image_id", "sha256"), ledger),
        "evidence/qa_report.csv": _table(
            ("record_id", "version", "auto_checks", "consistency_checks", "consistency_at_release"), qa
        ),
        "evidence/review_sheet.csv": _table(
            ("record_id", "version", "reviewer_id", "decided_at", "decision", "checks", "review_flags"), sheet
        ),
    }
    for name, data in files.items():
        out.write_bytes(root / name, data)
    return list(files)


def _data_files(
    ctx: ServiceContext, root: Path, rows: Sequence[Row], sheet: Sequence[Sequence[Any]]
) -> list[str]:
    names = []
    for r in rows:
        rid = r["record_id"]
        for f in out.copy_tree(ctx.paths.records_dir / rid, root / "records" / rid):
            names.append(f"records/{rid}/{f.name}")
    recs_l, imgs_l = _record_lines(ctx, rows), _image_lines(ctx, rows)
    files = {
        "records.jsonl": b"".join(raw + b"\n" for raw, _ in recs_l),
        "records.csv": _csv(RECORD_COLUMNS, [r for _, r in recs_l], record_csv),
        "images.jsonl": b"".join(raw + b"\n" for raw, _ in imgs_l),
        "images.csv": _csv(IMAGE_COLUMNS, [r for _, r in imgs_l], image_csv),
    }
    for name, data in files.items():
        out.write_bytes(root / name, data)
    return names + list(files) + _evidence(root, rows, sheet)


def build(
    ctx: ServiceContext,
    release_id: str,
    manifest: dict[str, Any],
    gate_report: list[dict[str, str]],
    rows: Sequence[Row],
    sheet: Sequence[Sequence[Any]],
    catalogue: cat.Catalogue | None = None,
) -> str:
    """Write the package; returns the SHA-256 of the zip. The manifest gets ``files`` and is validated."""
    tmp = ctx.paths.release_tmp / release_id
    out.discard(tmp)
    root = tmp / "content"
    if catalogue is not None:
        out.write_bytes(root / "catalogue.csv", cat.to_csv(catalogue))
        members = ["catalogue.csv"]
    else:
        members = _data_files(ctx, root, rows, sheet)
    out.write_bytes(root / "gate_report.json", json_line({"release_id": release_id, "gate": gate_report}))
    members.append("gate_report.json")
    manifest["files"] = [{"path": p, "sha256": mf.sha256_file(root / p)} for p in sorted(members)]
    mf.validate(manifest)
    out.write_bytes(root / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"))
    members.append("manifest.json")
    out.write_bytes(root / "MANIFEST.sha256", mf.checksum_lines(root, members))
    members.append("MANIFEST.sha256")
    final = tmp / "final"
    final.mkdir(parents=True)
    zip_path = final / f"{release_id}.zip"
    out.write_zip(root, sorted(members), zip_path)
    digest = mf.sha256_file(zip_path)
    out.write_bytes(final / f"{release_id}.zip.sha256", f"{digest}  {release_id}.zip\n".encode())
    for name in ("manifest.json", "gate_report.json"):
        out.write_bytes(final / name, (root / name).read_bytes())
    out.install(final, ctx.paths.releases_dir / release_id)
    out.discard(tmp)
    return digest
