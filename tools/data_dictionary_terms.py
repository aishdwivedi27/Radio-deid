"""Meaning of every released JSON/CSV column, for ``tools/data_dictionary.py`` (Phase 7, SPEC §5.2, §13.4-13.5).

One ``Field`` per CSV column (``csv``) and/or JSON leaf (``json``, dotted, ``[]`` for list items). The check in
``tools/data_dictionary.py`` compares these lists with ``app/deid/record/columns.py``,
``app/deid/release/catalogue.py`` and ``docs/schemas/*.schema.json``, so a new column cannot ship without a
meaning here. Examples for records and images come from ``docs/examples/``; the others are given below.
All examples are invented.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    csv: str | None
    json: tuple[str, ...]
    type: str
    meaning: str
    example: str = ""


def f(
    csv: str | None, json: str | tuple[str, ...] | None, type_: str, meaning: str, example: str = ""
) -> Field:
    paths = (json,) if isinstance(json, str) else (json or ())
    return Field(csv, paths, type_, meaning, example)


DT = "date-time (ISO 8601 with offset)"

RECORDS: list[Field] = [
    f("record_id", "record_id", "string `S` + 12 hex", "De-identification number of the study. Same in folder, file names, DICOM header (AccessionNumber, StudyID), report header block and every row (SPEC §3). Keyed HMAC of the original study; not reversible without the centre's key."),
    f("record_version", "record_version", "integer ≥ 1", "Version of the record. A re-sent study with new images becomes version n+1; each version is one row. Use the highest version per `record_id` for the current state."),
    f("patient_code", "patient_code", "string `P` + 12 hex", "Pseudonymous patient code (keyed HMAC of the patient ID). Same patient, same code, across studies. Written to DICOM PatientID and PatientName."),
    f("modalities", "modalities", "list of DICOM modality codes", "Modalities in the study (e.g. CR, DX, CT, MR, US, MG). CSV: joined with `|`."),
    f("body_part", "body_part", "string", "DICOM BodyPartExamined of the first image, as sent by the scanner."),
    f("study_description", "study_description", "string", "DICOM StudyDescription after identifier scrubbing; removed values show as `[REDACTED]`."),
    f("study_date", "study_date", "date `YYYY-MM-DD`, `YYYY` or empty", "Study date after the date rule in `date_mode`. With `shift`, every date of a patient moves by the same secret number of days, so intervals stay true but the calendar date is not the real one."),
    f("date_mode", "date_mode", "`shift` | `year_only` | `remove`", "How dates were treated. Always `shift` while an ethics approval is active."),
    f("patient_sex", "patient_sex", "`M` | `F` | `O` | empty", "DICOM PatientSex; empty when not recorded."),
    f("patient_age", "patient_age", "DICOM age string `nnnY` (or D/W/M)", "Age at the study, capped: ages above 89 are written as 090Y."),
    f("manufacturer", "manufacturer", "string", "Scanner manufacturer (DICOM Manufacturer)."),
    f("model", "model", "string", "Scanner model (DICOM ManufacturerModelName)."),
    f("n_series", "n_series", "integer ≥ 0", "Number of series in this version."),
    f("n_images", "n_images", "integer ≥ 1", "Number of DICOM files in this version."),
    f("image_ids", "image_ids", "list of image IDs", "Image IDs of this version (`<record_id>-<series:4>-<instance:6>`, optional `-b`..`-z` on a collision). CSV: joined with `|`."),
    f("report_present", "report.present", "boolean", "true when a report was matched to the study by ID. false = image-only record (reports are optional; never matched by name, SPEC §6.2)."),
    f("report_file", "report.file", "path or empty", "Redacted report, relative to `output/`: `records/<record_id>/<record_id>_report.txt`. Empty for image-only records."),
    f("report_sha256", "report.sha256", "64 hex or empty", "SHA-256 of the redacted report file."),
    f("report_source_format", "report.source_format", "`txt` | `docx` | `pdf` | empty", "Format of the original report."),
    f("report_extraction", "report.extraction", "`native` | `ocr` | empty", "`ocr` when report text was read by OCR from a scanned PDF page; such text may hold reading errors."),
    f("report_redactions_total", None, "integer ≥ 0", "CSV only: total redactions in the report (sum of `report_redactions`)."),
    f("report_redactions", "report.redactions", "map rule → count", "Redactions in the report by rule (e.g. LABELLED_FIELD, NAME, DATE, PHONE). CSV: `KEY:n|KEY:n`. Counts only; the removed text is not kept."),
    f("ocr_regions_masked", "ocr_regions_masked", "integer ≥ 0", "Burned-in text regions masked in the pixels of all images of this version."),
    f("images_excluded_total", None, "integer ≥ 0", "CSV only: files of the study left out (sum of `images_excluded`)."),
    f("images_excluded", ("images_excluded[].reason", "images_excluded[].count"), "list of {reason, count}", "Files of the study not released, by reason (e.g. dose report screen, secondary capture, non-image). CSV: `reason:n|reason:n`."),
    f("qa_auto", "qa.auto_checks", "map check → `pass` | `fail` | `n/a`", "Automatic checks A1-A7 (SPEC §6.1). JSON: per check. CSV: overall `pass` or `fail`. Released records always pass."),
    f("qa_consistency", "qa.consistency_checks", "map check → `pass` | `fail`", "ID consistency checks C1-C8 (SPEC §3.2). JSON: per check. CSV: overall. Released records always pass."),
    f("reviewer_id", "qa.reviewer_id", "string", "Internal user ID of the approving reviewer (e.g. `u_0003`); not a name."),
    f("decision", "qa.decision", "`approved`", "Review decision. Only approved records are appended."),
    f("decided_at", "qa.decided_at", DT, "Time of the approval (real time, not shifted)."),
    f(None, "qa.face_in_scan", "`true` or absent", "JSON only: a head-region CT/MR processed without defacing (rules 1.3, D-068); the face can be rebuilt from the images. Released only when the ethics approval lists the face amendment reference (gate G9).", "true"),
    f("job_id", "job_id", "string `J<date>-<time>`", "Processing job that produced this version."),
    f("processed_at", "processed_at", DT, "Time the de-identification ran."),
    f("finalised_at", "finalised_at", DT, "Time the version was written to the output."),
    f("pipeline_version", "pipeline_version", "semantic version", "Version of the de-identification pipeline. Any change to the tag allowlist or redaction rules raises it."),
    f("key_fingerprint", "key_fingerprint", "16 hex", "First 16 hex of SHA-256 of the centre's key: tells which key made the IDs. Never the key itself."),
    f("age_band", "age_band", "`00-04` … `85-89`, `90+`", "5-year band of the capped age."),
    f("finding_category", "finding_category", "code", "Main finding chosen by the reviewer, from `docs/schemas/finding_categories.json` (e.g. NORMAL, FRACTURE, NODULE_MASS). Not a diagnosis; a coarse label for selection. Optional: empty when the reviewer left it untagged."),
    f("consent_basis", "consent_basis", "`waiver` | `consent_flag`", "`waiver`: study on or before the ethics cut-off date (consent waived by the ethics committee). `consent_flag`: later study with recorded patient consent."),
    f("cohort_ref", "cohort_ref", "string", "Ethics approval reference active when the record was finalised."),
    f("rules_version", "rules_version", "string", "Version of the eligibility rules (`docs/schemas/exclusion_rules.json`) applied."),
]  # fmt: skip

IMAGES: list[Field] = [
    f("image_id", "image_id", "string", "Image ID; also the DICOM file name and written to ImageComments."),
    f("record_id", "record_id", "string", "Record the image belongs to."),
    f("record_version", "record_version", "integer ≥ 1", "Record version that first added this image. Images are never repeated in a later version."),
    f("patient_code", "patient_code", "string", "Pseudonymous patient code (as in records)."),
    f("file", "file", "path", "DICOM file, relative to `output/`: `records/<record_id>/<image_id>.dcm`."),
    f("sha256", "sha256", "64 hex", "SHA-256 of the released DICOM file."),
    f("bytes", "bytes", "integer", "File size in bytes."),
    f("modality", "modality", "DICOM modality code", "Modality of this image."),
    f("sop_class", "sop_class", "DICOM UID", "SOP Class UID (kind of DICOM object)."),
    f("series_number", "series_number", "integer", "DICOM SeriesNumber."),
    f("instance_number", "instance_number", "integer", "DICOM InstanceNumber."),
    f("frames", "frames", "integer ≥ 1", "Number of frames (1 for single-frame images)."),
    f("rows", "rows", "integer", "Pixel rows."),
    f("columns", "columns", "integer", "Pixel columns."),
    f("bits_stored", "bits_stored", "integer", "DICOM BitsStored."),
    f("photometric", "photometric", "string", "DICOM PhotometricInterpretation (e.g. MONOCHROME1, MONOCHROME2, RGB)."),
    f("pixel_spacing", "pixel_spacing", "[row mm, column mm] or empty", "Pixel spacing in mm (PixelSpacing, else ImagerPixelSpacing). CSV: `row|column`. Empty when unknown."),
    f("view_position", "view_position", "string", "DICOM ViewPosition (e.g. PA, AP, LAT)."),
    f("laterality", "laterality", "string", "Laterality (L/R) when recorded."),
    f("body_part", "body_part", "string", "DICOM BodyPartExamined of this image."),
    f("transfer_syntax", "transfer_syntax", "DICOM UID", "Transfer syntax of the released file."),
    f("burned_in_text_masked", "burned_in_text_masked", "boolean", "true when burned-in text was found and masked in this image's pixels."),
    f("ocr_regions", "ocr_regions", "integer ≥ 0", "Number of masked text regions in this image."),
    f("finalised_at", "finalised_at", DT, "Time the image was written to the output."),
]  # fmt: skip

WITHDRAWALS: list[Field] = [
    f("record_id", "record_id", "string", "Withdrawn record (all its versions).", "S7DB2DCB7C0A0"),
    f("patient_code", "patient_code", "string", "Patient whose records were withdrawn.", "P3F9A1C07B2E4"),
    f("reason", "reason", "`OPT_OUT` | `STAFF_VIP` | `DEFECT`", "Why: the patient opted out, is on the centre's staff/VIP list, or (`DEFECT`) the record was withdrawn by the centre for a de-identification defect. Delete withdrawn records as your licence requires.", "OPT_OUT"),
    f("list_version", "list_version", "integer ≥ 1 or empty", "Version of the imported patient list that caused it; empty for `DEFECT`.", "3"),
    f("withdrawn_at", "withdrawn_at", DT, "Time of withdrawal. Licensees holding the record are told per their licence.", "2026-11-02T10:15:00+05:30"),
]  # fmt: skip

CATALOGUE: list[Field] = [
    f("modality", None, "DICOM modality code", "Cell: modality.", "CT"),
    f("body_part", None, "string", "Cell: body part.", "CHEST"),
    f("age_band", None, "age band", "Cell: 5-year age band.", "40-44"),
    f("sex", None, "`M` | `F` | `O` | empty", "Cell: sex.", "F"),
    f("finding_category", None, "code", "Cell: finding category.", "NODULE_MASS"),
    f("year", None, "`YYYY`", "Cell: shifted study year.", "2026"),
    f("patients", None, "integer or `<k`", "Distinct patients in the cell. Fewer than k (default 5) is shown as `<5`.", "12"),
    f("records", None, "integer or `<k`", "Records in the cell; `<k` when the cell has fewer than k patients.", "14"),
    f("images", None, "integer or `<k`", "Images in the cell; `<k` when the cell has fewer than k patients.", "1260"),
]  # fmt: skip

MANIFEST: list[Field] = [
    f(None, "release_id", "string", "Release number; also the folder and zip name.", "R3A9F00C21B7E"),
    f(None, "export_type", "`release` | `reid_sample` | `catalogue`", "What was exported.", "release"),
    f(None, "licensee_id", "string", "Recipient from the licensee register (an ID, not the legal name).", "LIC-0002"),
    f(None, "channel", "`marketplace` | `direct` | `custom` | `internal_annotation` | `reid_test`", "Channel of the export.", "direct"),
    f(None, "dac_approval_ref", "string or null", "Data access committee approval reference for this recipient.", "DAC-2026-07"),
    f(None, "protocol_version", "string or null", "Ethics protocol version; null when the approval was recorded by attestation (CR-02).", "null"),
    f(None, "ec_name", "string or null", "Ethics committee name; null when the approval was recorded by attestation (CR-02).", "null"),
    f(None, "ec_approval_ref", "string", "Ethics approval reference number.", "EC-REF-EXAMPLE-001"),
    f(None, "ec_approval_date", "date", "Ethics approval date.", "2026-09-01"),
    f(None, "ec_approval_attested", "boolean", "True when the Custodian attested that the approval letter is read and held on file at the centre as a hard copy (CR-02).", "true"),
    f(None, "ec_approval_expiry", "date or null", "Approval expiry date; null when recorded by attestation (the centre tracks expiry).", "null"),
    f(None, "waiver_cutoff_date", "date or null", "Studies on or before this date fall under the consent waiver; null when recorded by attestation.", "null"),
    f(None, "consent_basis_counts.waiver", "integer", "Records released under the waiver.", "180"),
    f(None, "consent_basis_counts.consent_flag", "integer", "Records released with recorded consent.", "20"),
    f(None, "pipeline_version", "semantic version", "Pipeline version at release time.", "1.0.0"),
    f(None, "allowlist_version", "string", "Version of the DICOM tag allowlist.", "1.0"),
    f(None, "rules_version", "string", "Version of the eligibility rules.", "1.0"),
    f(None, "key_fingerprint", "16 hex", "Fingerprint of the key that made the IDs.", "same as key_fingerprint in records"),
    f(None, "cohort_filter", "object or null", "Selection inside the approved cohort for a custom release (modality, body part, age band, sex, finding category, year range).", "null"),
    f(None, "counts.records", "integer", "Records in the export.", "200"),
    f(None, "counts.images", "integer", "Images in the export.", "4120"),
    f(None, "counts.by_modality", "map modality → count", "Records per modality.", '{"CT": 120, "CR": 80}'),
    f(None, "exclusions_by_reason", "map reason → count", "Studies screened out by eligibility rule, by reason (counts only).", '{"AGE_UNDER_18": 14}'),
    f(None, "small_group_suppressed_count", "integer", "Records withheld because their group had fewer than k patients.", "9"),
    f(None, "withdrawn_excluded_count", "integer", "Withdrawn records left out.", "2"),
    f(None, "optout_list_version", "string", "Opt-out list version imported before CR-02; empty since opt-out is kept by the centre outside the app.", '""'),
    f(None, "reid_test_refs", "list of strings", "Passed re-identification tests covering the modalities.", '["REID-1"]'),
    f(None, "gate[].check", "`G1` … `G11`", "Release gate check (SPEC §13.3).", "G8"),
    f(None, "gate[].result", "`pass` | `fail` | `n/a`", "Result. A package is written only when none fails.", "pass"),
    f(None, "gate[].reason", "string", "Short reason, counts only.", "0 groups below k"),
    f(None, "files[].path", "path", "File in the package.", "records/S7DB2DCB7C0A0/S7DB2DCB7C0A0-0002-000001.dcm"),
    f(None, "files[].sha256", "64 hex", "SHA-256 of that file.", "same form as sha256 in images"),
    f(None, "created_by", "string", "Internal user ID that made the export.", "u_0003"),
    f(None, "created_at", DT, "Time the export was made.", "2026-12-02T15:40:00+05:30"),
]  # fmt: skip
