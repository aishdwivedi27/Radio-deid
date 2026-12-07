"""Data dictionary covers every released column (Phase 7 inc8; SPEC §5.2, §13.4-13.5). TR-DEID-10, TR-REL-01.

The terms are checked against the code's CSV column lists and ``docs/schemas``, never against the
git-ignored ``docs/DATA_DICTIONARY.md``, so the test runs the same in CI.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import data_dictionary as dd
from tools import data_dictionary_terms as terms


def test_every_column_and_schema_field_is_described() -> None:
    assert dd.problems() == []


def test_a_new_csv_column_without_a_meaning_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    name, fields, columns, schema, title = dd.DATASETS[0]
    assert columns is not None
    monkeypatch.setattr(dd, "DATASETS", [(name, fields, (*columns, "new_column"), schema, title)])
    assert any("records: CSV columns differ" in p and "new_column" in p for p in dd.problems())


def test_a_new_schema_field_without_a_meaning_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    name, fields, columns, schema, title = dd.DATASETS[1]
    monkeypatch.setattr(dd, "DATASETS", [(name, fields[:-1], None, schema, title)])
    assert any("images: JSON fields differ" in p and "finalised_at" in p for p in dd.problems())


def test_schema_leaves_open_nested_objects_and_lists() -> None:
    schema = {
        "properties": {
            "a": {"type": "string"},
            "b": {"type": "object", "properties": {"c": {"type": "integer"}}},
            "d": {"type": "array", "items": {"properties": {"e": {"type": "string"}}}},
            "m": {"type": "object", "additionalProperties": {"type": "integer"}},
        }
    }
    assert dd.schema_leaves(schema) == ["a", "b.c", "d[].e", "m"]


def test_render_has_every_dataset_and_no_planted_identifier(tmp_path: Path) -> None:
    out = tmp_path / "dd.md"
    assert dd.main(["--check", "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    for name, fields, *_ in dd.DATASETS:
        assert f"## {name}" in text
        assert all(f"`{fl.csv}`" in text for fl in fields if fl.csv)
    assert "anonymised" not in text.replace("pseudonymised, not anonymised", "")
    assert "irreversible" not in text.lower()
    csv_columns = sum(
        1 for fl in terms.RECORDS if fl.csv
    )  # JSON-only fields (qa.face_in_scan) have no column
    assert csv_columns == 40 and len(terms.IMAGES) == 24
