// Review screen fixtures: synthetic, de-identified data shaped like GET /api/pending and /api/pending/{rid}.
import type { PendingDetail, PendingItem, ReviewOptions } from "../../api/review";

export const RID = "S7DB2DCB7C0A0";
export const RID2 = "S1004BF1090B9";
export const RID3 = "S5CEEF2AC2A6A";
const PCODE = "P3F9A1C07B2E4";
const IMG = [`${RID}-0001-000001`, `${RID}-0002-000001`];

const AUTO = { A1: "pass", A2: "pass", A3: "pass", A4: "pass", A5: "pass", A6: "pass", A7: "pass" };
const CONS = { C1: "pass", C2: "pass", C3: "pass", C4: "pass", C5: "pass", C6: "pass", C7: "pass", C8: "pass" };

export const OPTIONS: ReviewOptions = {
  reject_reasons: [{ code: "burned_in_text_visible", label: "Burned-in text still visible" }, { code: "other", label: "Other (note required)" }],
  exclude_reasons: [{ code: "MEDICO_LEGAL", label: "Medico-legal case" }],
  finding_categories: [{ code: "NORMAL", label: "No significant abnormality" }, { code: "NODULE_MASS", label: "Nodule or mass" }],
};

export function item(rid: string, over: Partial<PendingItem> = {}): PendingItem {
  return {
    record_id: rid, version: 1, state: "awaiting_review", job_id: "J20261129-101500-ab12", modalities: ["CR"],
    body_part: "CHEST", n_images: 1, report_present: true, review_flags: [], findings_count: 0,
    created_at: "2026-11-29T10:16:00+05:30", self_review_blocked: false, ...over,
  };
}

export const QUEUE: PendingItem[] = [item(RID2), item(RID, { modalities: ["CT"], n_images: 2 }), item(RID3)];

export function detail(over: Partial<PendingDetail> = {}): PendingDetail {
  const imageRows = IMG.map((id, i) => ({ image_id: id, record_id: RID, patient_code: PCODE, instance: i + 1 }));
  const row = { record_id: RID, patient_code: PCODE, modalities: ["CT"], body_part: "CHEST", image_ids: IMG,
    qa: { auto_checks: AUTO, consistency_checks: CONS } };
  return {
    record_id: RID, version: 1, state: "awaiting_review", job_id: "J20261129-101500-ab12", review_flags: [],
    findings: [], banners: [], no_report: false, banner_text: null, hold_reason: null, review_mode: "every_record",
    self_review_blocked: false, viewed_full: [], centre_decision: { decision: null, decided_at: null }, face_in_scan: false,
    required_checks: [{ code: "no_face_visible", label: "No face visible" },
      { code: "no_sensitive_context", label: "No recognisable person, medico-legal or sensitive context noticed" }],
    note_required: false, full_view_required: false, finding_category_prefill: "NORMAL",
    preview_url: `/api/pending/${RID}/preview.png`,
    images: IMG.map((id) => ({ image_id: id, url: `/api/pending/${RID}/image/${id}.png`,
      full_url: `/api/pending/${RID}/image/${id}.png?full=1`, new: true, modality: "CT", ocr_regions: 0 })),
    report: { present: true, text: `DE-IDENTIFIED REPORT\nRecord ID: ${RID}\nPatient code: ${PCODE}\n\nLungs clear.`,
      source_format: "pdf", extraction: "text" },
    append_preview: {
      record: { json: row, csv_header: "record_id,patient_code", csv_row: `${RID},${PCODE}` },
      images: { json: imageRows, csv_header: "image_id,record_id", csv_rows: IMG.map((id) => `${id},${RID}`) },
      filled_at_approval: ["finalised_at", "reviewer_id", "finding_category"],
    },
    ...over,
  };
}
