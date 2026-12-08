"""OHIF ``dicomjson`` study description for one pending record (owner, D-071). TR-REV-05.

Built from the de-identified pending DICOM files only (the allowlist rebuild has already run), so every
value here is also in the output. Pixel data is not read; OHIF fetches each file from ``url_for(image_id)``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pydicom
from pydicom.dataset import Dataset
from pydicom.multival import MultiValue

STUDY_KEYS = ("StudyInstanceUID", "StudyDate", "StudyTime", "StudyDescription", "AccessionNumber",
              "PatientID", "PatientName", "PatientSex", "PatientAge")  # fmt: skip
SERIES_KEYS = ("SeriesInstanceUID", "SeriesNumber", "SeriesDescription", "Modality", "SliceThickness")
INSTANCE_KEYS = (
    "SOPClassUID", "SOPInstanceUID", "StudyInstanceUID", "SeriesInstanceUID", "Modality", "InstanceNumber",
    "AcquisitionNumber", "Rows", "Columns", "NumberOfFrames", "SamplesPerPixel", "PhotometricInterpretation",
    "PlanarConfiguration", "BitsAllocated", "BitsStored", "HighBit", "PixelRepresentation", "PixelSpacing",
    "ImagerPixelSpacing", "SliceThickness", "SliceLocation", "ImageOrientationPatient",
    "ImagePositionPatient",
    "FrameOfReferenceUID", "ImageType", "WindowCenter", "WindowWidth", "RescaleIntercept", "RescaleSlope",
    "RescaleType", "ViewPosition", "Laterality", "ImageLaterality",
)  # fmt: skip


def _plain(value: Any) -> Any:
    """JSON form of a DICOM value: numbers stay numbers, multi-values become lists, the rest strings."""
    if isinstance(value, MultiValue | list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, int):  # also IS
        return int(value)
    if isinstance(value, float):  # also DSfloat
        return float(value)
    return str(value)


def _pick(ds: Dataset, keys: Sequence[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in keys:
        value = ds.get(key)
        if value is not None and value != "":
            out[key] = _plain(value)
    return out


def build_manifest(images: Sequence[tuple[str, Path]], url_for: Callable[[str], str]) -> dict[str, Any]:
    """``images`` = (image_id, pending .dcm path) in image order; ``url_for`` gives the file URL OHIF
    loads."""
    study: dict[str, Any] = {}
    series: dict[str, dict[str, Any]] = {}
    for image_id, path in images:
        ds = pydicom.dcmread(path, stop_before_pixels=True)
        if not study:
            study = _pick(ds, STUDY_KEYS)
        uid = str(ds.get("SeriesInstanceUID", ""))
        entry = series.setdefault(uid, {**_pick(ds, SERIES_KEYS), "instances": []})
        instance = {"metadata": _pick(ds, INSTANCE_KEYS), "url": f"dicomweb:{url_for(image_id)}"}
        entry["instances"].append(instance)
    modalities = sorted({s.get("Modality", "") for s in series.values()} - {""})
    study.update({"Modalities": modalities, "NumInstances": len(images), "series": list(series.values())})
    return {"studies": [study]}
