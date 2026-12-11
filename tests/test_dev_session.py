"""tools/dev_session.py: throwaway data folder outside the repo, deleted on exit; inputs read only."""

from __future__ import annotations

import os
from pathlib import Path

from tools import dev_session as ds


def test_session_root_is_outside_repo(tmp_path: Path) -> None:
    root = ds.session_root(tmp_path)
    assert root == tmp_path / ds.SESSION_NAME
    assert ds.REPO not in ds.session_root().parents


def test_destroy_removes_folder_and_contents(tmp_path: Path) -> None:
    root = tmp_path / "s"
    (root / "data" / "app_data").mkdir(parents=True)
    (root / "data" / "app_data" / "app.db").write_bytes(b"x")
    assert ds.destroy(root)
    assert not root.exists()
    assert ds.destroy(root)  # already gone


def test_input_roots_skip_missing_station_inbox(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    roots = ds.input_roots([str(inbox)], station_inboxes=(tmp_path / "missing", inbox))
    assert roots == [ds.REPO / "reference", inbox.resolve()]


def test_env_ignores_settings_files(tmp_path: Path) -> None:
    env = ds.session_env(tmp_path, 8765, [tmp_path / "a", tmp_path / "b"])
    assert env["DEID_SETTINGS"] == str(tmp_path / "none.toml")
    assert env["DEID_DATA_ROOT"] == str(tmp_path / "data")
    assert env["DEID_INPUT_ROOTS"].split(os.pathsep) == [str(tmp_path / "a"), str(tmp_path / "b")]
    assert env["DEID_VIEWER_PORT"] == "8766"
