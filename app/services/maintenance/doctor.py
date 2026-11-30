"""``python -m app doctor``: the station self-check (SPEC §15.4; T22; TR-INST-01..04, TR-PLAT-01).

Prints one line per check: ``PASS|WARN|FAIL  <name>: <message>``. Exit code 1 if any line is FAIL.
Checks: Python version and no ``-O``, packages, OCR and spaCy models, data_root and its folders, app_data
permissions, cloud sync, disk encryption (WARN only), free disk space, port, SQLite version and integrity,
migrations, audit chain and head anchor, key file, clock. Read-only: doctor never creates the database,
the key or any folder. Messages hold folder paths of the station itself, never patient data.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

from app.config import Settings
from app.services.maintenance import doctor_data
from app.services.maintenance.doctor_line import FAIL, PASS, WARN, Line
from app.services.maintenance.host import HostProbe

PACKAGES = (
    "fastapi", "uvicorn", "sqlalchemy", "alembic", "jsonschema", "filelock", "multipart", "argon2",
    "pydicom", "gdcm", "numpy", "PIL", "docx", "pypdfium2", "rapidocr_onnxruntime", "onnxruntime",
    "presidio_analyzer", "spacy", "en_core_web_sm", "cryptography",
)  # fmt: skip
OCR_MODELS = (
    "ch_PP-OCRv4_det_infer.onnx",
    "ch_PP-OCRv4_rec_infer.onnx",
    "ch_ppocr_mobile_v2.0_cls_infer.onnx",
)
CLOUD_MARKERS = ("onedrive", "icloud", "mobile documents", "google drive", "googledrive", "dropbox",
                 "cloudstorage", "box sync")  # fmt: skip
MIN_FREE_GB = 20.0


def check_python() -> list[Line]:
    v = sys.version_info
    out = [Line(PASS if (v.major, v.minor) == (3, 12) else FAIL, "python", f"{v.major}.{v.minor}.{v.micro}")]
    if sys.flags.optimize:
        out.append(Line(FAIL, "python -O", "the app must not run with -O (asserts are part of the checks)"))
    return out


def check_packages(names: Iterable[str] = PACKAGES) -> list[Line]:
    missing = [n for n in names if importlib.util.find_spec(n) is None]
    if missing:
        return [Line(FAIL, "packages", "missing: " + ", ".join(missing))]
    return [Line(PASS, "packages", f"{len(tuple(names))} required packages installed")]


def check_models() -> list[Line]:
    out = []
    spec = importlib.util.find_spec("rapidocr_onnxruntime")
    folder = Path(spec.origin).parent / "models" if spec and spec.origin else None
    missing = [m for m in OCR_MODELS if folder is None or not (folder / m).is_file()]
    out.append(
        Line(FAIL, "OCR models", "missing: " + ", ".join(missing))
        if missing
        else Line(PASS, "OCR models", f"{len(OCR_MODELS)} RapidOCR models present")
    )
    try:
        nlp = importlib.import_module("en_core_web_sm").load()
        out.append(Line(PASS, "spaCy model", f"en_core_web_sm {nlp.meta.get('version', '?')} loads"))
    except Exception as exc:  # noqa: BLE001 - any load failure is a FAIL line, not a crash
        out.append(Line(FAIL, "spaCy model", f"en_core_web_sm does not load ({type(exc).__name__})"))
    return out


def is_cloud_synced(path: Path, env: dict[str, str] | None = None) -> bool:
    env = dict(os.environ) if env is None else env
    text = str(path).lower().replace("\\", "/")
    if any(marker in text for marker in CLOUD_MARKERS):
        return True
    for var in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        root = env.get(var)
        if root and text.startswith(str(Path(root)).lower().replace("\\", "/")):
            return True
    return False


def check_cloud(settings: Settings, app_dir: Path, env: dict[str, str] | None = None) -> list[Line]:
    synced = [str(p) for p in (settings.data_root, settings.app_data_dir, settings.output_root, app_dir)
              if is_cloud_synced(p, env)]  # fmt: skip
    if synced:
        return [Line(FAIL, "cloud sync", "folder is cloud-synced: " + "; ".join(synced))]
    return [Line(PASS, "cloud sync", "no app or data folder is inside a cloud-synced folder")]


def check_encryption(settings: Settings, probe: HostProbe) -> list[Line]:
    state = probe.encryption(settings.data_root)
    if state is True:
        return [Line(PASS, "encryption", "the data drive is encrypted")]
    if state is False:
        return [Line(WARN, "encryption", "not encrypted: turn on BitLocker / FileVault (guide A3, B3, B4)")]
    hint = ""
    if probe.platform == "win32":
        hint = " (run doctor from an administrator PowerShell to check BitLocker)"
    return [Line(WARN, "encryption", "could not confirm the data drive is encrypted" + hint)]


def check_disk(settings: Settings, probe: HostProbe) -> list[Line]:
    free = probe.free_gb(settings.data_root)
    if free is None:
        return [Line(FAIL, "disk space", "data folder not found")]
    level = PASS if free >= MIN_FREE_GB else WARN
    return [Line(level, "disk space", f"{free:.0f} GB free on the data drive")]


def check_port(settings: Settings, probe: HostProbe) -> list[Line]:
    if probe.port_free(settings.port):
        return [Line(PASS, "port", f"{settings.port} is free on 127.0.0.1")]
    if probe.our_app_on_port(settings.port):
        return [Line(PASS, "port", f"{settings.port} is in use by this app (it is running)")]
    return [Line(FAIL, "port", f"port {settings.port} in use by another program")]


def run_checks(settings: Settings, app_dir: Path, probe: HostProbe | None = None) -> list[Line]:
    probe = probe or HostProbe()
    steps: list[Callable[[], list[Line]]] = [
        check_python,
        check_packages,
        check_models,
        lambda: doctor_data.check_folders(settings),
        lambda: doctor_data.check_permissions(settings, probe),
        lambda: check_cloud(settings, app_dir),
        lambda: check_encryption(settings, probe),
        lambda: check_disk(settings, probe),
        lambda: check_port(settings, probe),
        lambda: doctor_data.check_database(settings),
        lambda: doctor_data.check_key(settings, probe),
        lambda: doctor_data.check_clock_now(settings),
    ]
    lines: list[Line] = []
    for step in steps:
        try:
            lines += step()
        except Exception as exc:  # noqa: BLE001 - one broken check must not hide the others
            name = getattr(step, "__name__", "check")
            lines.append(Line(FAIL, name, f"check crashed ({type(exc).__name__})"))
    return lines


def main(settings: Settings, app_dir: Path, probe: HostProbe | None = None) -> int:
    lines = run_checks(settings, app_dir, probe)
    for line in lines:
        print(line)
    failed = sum(line.level == FAIL for line in lines)
    warned = sum(line.level == WARN for line in lines)
    print(f"doctor: {len(lines)} checks, {failed} FAIL, {warned} WARN")
    return 1 if failed else 0
