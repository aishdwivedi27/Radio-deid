// Records fixtures: synthetic, de-identified data shaped like GET /api/records, /api/records/{rid} and
// /api/records/filters.
import type { RecordDetail, RecordFacets, RecordItem, RecordPage } from "../../api/records";

export const RID = "S9EA66D9DB208";
export const RID2 = "SDF16E5BBC6EB";
const PCODE = "PB425DB14703A";

export const FACETS: RecordFacets = {
  modalities: ["CR", "CT"],
  body_parts: ["CHEST", "LEG"],
  finding_categories: [{ code: "NODULE_MASS", label: "Nodule or mass" }, { code: "NORMAL", label: "No significant abnormality" }],
  reviewers: [{ user_id: "u_d31e87e8", username: "reviewer1" }],
};

export function rec(rid: string, over: Partial<RecordItem> = {}): RecordItem {
  return {
    record_id: rid, patient_code: PCODE, modalities: ["CT"], body_part: "CHEST", n_images: 20, report_present: true,
    redactions: 7, text_masked: 2, finding_category: "NODULE_MASS", version: 1,
    finalised_at: "2026-11-29T16:38:08+05:30", reviewer_id: "u_d31e87e8", withdrawn: false, ...over,
  };
}

export function page(items: RecordItem[], over: Partial<RecordPage> = {}): RecordPage {
  return { items, page: 1, per_page: 50, total: items.length, pages: 1, ...over };
}

const IMG = [`${RID}-0003-000001`, `${RID}-0003-000002`];

export function detail(over: Partial<RecordDetail> = {}): RecordDetail {
  const row = { record_id: RID, patient_code: PCODE, modalities: ["CT"], body_part: "CHEST", n_images: 2, image_ids: IMG };
  return {
    record_id: RID, patient_code: PCODE, state: "finalised", finalised_version: 2,
    versions: [
      { version: 1, state: "finalised", finalised_at: "2026-11-28T10:00:00+05:30", reviewer_id: "u_d31e87e8", finding_category: "NORMAL", row: { ...row, n_images: 1 } },
      { version: 2, state: "finalised", finalised_at: "2026-11-29T16:38:08+05:30", reviewer_id: "u_d31e87e8", finding_category: "NODULE_MASS", row },
    ],
    images: IMG.map((id, i) => ({ image_id: id, record_version: i + 1, modality: "CT", ocr_regions: 0, sha256: "ab".repeat(32) })),
    report_text: `DE-IDENTIFIED REPORT\nRecord ID: ${RID}\nPatient code: ${PCODE}\n\nNodule right upper lobe.`,
    record_json: row,
    preview_url: `/api/records/${RID}/preview.png`,
    badge: { status: "green", checks: { C1: "pass", C2: "pass", C8: "pass" }, findings: [] },
    ...over,
  };
}
