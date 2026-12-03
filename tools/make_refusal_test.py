#!/usr/bin/env python3
"""Write ``reference/refusal_test/`` (SPEC §15.1): one FAKE DICOM file **without** the synthetic markers.

It proves pre-approval refusal at install (INSTALL_GUIDE C8): dropped into a job before the ethics approval,
the app must refuse it with "No real patient data may be processed before the ethics approval is
recorded." It is not a patient: every value is invented and says so, the image is a flat test pattern.
``demo-figures`` must refuse it too. The bytes are deterministic (fixed UIDs and values) and pinned by
``SHA256`` below; a test checks this script still makes exactly that file.

The ``.dcm`` itself is not committed (``.gitignore`` admits only the pinned public NEMA radiographs, and
the synthetic-marker check would rightly flag it). This script is the committed source; the release build
runs it to put ``reference/refusal_test/`` into the package (SPEC §15.1).

Usage (PowerShell and zsh alike): ``python tools/make_refusal_test.py [out_dir]``
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import UID, ExplicitVRLittleEndian

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "reference" / "refusal_test"
NAME = "REFUSAL_TEST.dcm"
SHA256 = "0d30f34791681d3579f576b095f0f067f162640cd5c706601d4214e049e75ac7"  # pragma: allowlist secret
CR_SOP = UID("1.2.840.10008.5.1.4.1.1.1")
ROOT_UID = "2.25.112233445566778899001122334455"
README = """Refusal test (not a patient)

REFUSAL_TEST.dcm is an invented DICOM file WITHOUT the synthetic markers
(InstitutionName is not "SYNTHETIC-DEMO", PatientID does not start "DEMO-").
Every value in it is made up; the image is a flat test pattern.

Use it once at install (INSTALL_GUIDE step C8): before the ethics approval is
recorded, drop it into a job. The app must refuse it with:
  "No real patient data may be processed before the ethics approval is recorded."
python -m app demo-figures must refuse this folder too.
"""


def dataset() -> Dataset:
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.MediaStorageSOPClassUID = CR_SOP
    ds.file_meta.MediaStorageSOPInstanceUID = UID(ROOT_UID + ".3")
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds.SOPClassUID, ds.SOPInstanceUID = CR_SOP, ROOT_UID + ".3"
    ds.Modality = "CR"
    ds.PatientName = "REFUSAL^TEST^NOT A PATIENT"
    ds.PatientID = "REFUSAL-TEST-0001"
    ds.PatientSex, ds.PatientAge = "O", "040Y"
    ds.InstitutionName = "REFUSAL TEST - NOT A PATIENT"
    ds.StudyDescription = "Refusal test file - invented values"
    ds.StudyInstanceUID, ds.SeriesInstanceUID = ROOT_UID + ".1", ROOT_UID + ".2"
    ds.StudyDate, ds.StudyTime, ds.AccessionNumber = "20260101", "120000", "REFUSAL-0001"
    ds.SeriesNumber, ds.InstanceNumber = 1, 1
    ds.Rows = ds.Columns = 64
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
    pattern = np.tile(np.arange(64, dtype=np.uint16) * 64, (64, 1))
    ds.PixelData = pattern.tobytes()
    return ds


def main(out: Path = OUT) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    target = out / NAME
    dataset().save_as(target, enforce_file_format=True)
    (out / "README.txt").write_bytes(README.encode("utf-8"))
    return target


if __name__ == "__main__":
    print(main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT).name)
