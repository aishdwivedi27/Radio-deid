// Plain-English text for the automatic checks A1-A7 and the consistency checks C1-C8 (SPEC §3.2, §6.1).
export const CHECK_TEXT: Record<string, string> = {
  A1: "Header holds only allowlisted DICOM elements (no private tags, overlays or extra sequences).",
  A2: "No original identifier in any header, the report, record.json or a file name.",
  A3: "Patient Identity Removed and De-identification Method are set.",
  A4: "No mobile, Aadhaar, ABHA, PAN or e-mail pattern left in the report.",
  A5: "No original date or birth date; age is capped.",
  A6: "Pixel spacing is valid (not zero or missing).",
  A7: "No readable text left on the images after masking.",
  C1: "The folder name equals the Record ID.",
  C2: "Every file: Accession Number and Study ID equal the Record ID; Patient ID and Name equal the Patient code.",
  C3: "Every file: Image Comments equal its file name and Image ID, which starts with the Record ID.",
  C4: "The report's Record ID, Patient code and image list match the files (only when there is a report).",
  C5: "The image rows list exactly the image files: same IDs, count and SHA-256.",
  C6: "The record row's image count and IDs match; the report checksum matches the file.",
  C7: "No Record ID or Image ID collides with a finalised record of a different study.",
  C8: "record.json is byte-identical to the record's line in records.jsonl.",
};

export const FLAG_TEXT: Record<string, string> = {
  "A7-I": "Text was found inside the image area. Open every image at full size and check the pixels.",
  PREGNANCY_CHECK: "The study may show a pregnancy. Check that none is visible.",
  AGE_CHECK: "No age in the header or the report. Confirm from the images and report that the patient is 18 or over.",
  CENTRE_DECISION: "Face-near MR, not defaced. The Custodian must accept it as scanned before it can be approved.",
};

export const SOURCE_LABEL: Record<string, string> = { txt: "TXT", docx: "DOCX", pdf: "PDF" };

export const OCR_BANNER = "Scanned report: text was read by OCR; check spacing and missed lines closely.";

export function reportBadge(format: string | null, extraction: string | null): string {
  const base = SOURCE_LABEL[(format ?? "").toLowerCase()] ?? (format ?? "").toUpperCase();
  return extraction === "ocr" ? `${base || "PDF"} (OCR)` : base;
}
