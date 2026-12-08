// Review queue and review actions (SPEC §2, §6.3). Everything here is de-identified: record and image IDs,
// patient codes, redacted report text, rows exactly as they would be appended, PNGs of the pending files.
import { get, post } from "./http";

export type PendingState = "awaiting_review" | "auto_qa_failed";

export interface PendingItem {
  record_id: string;
  version: number;
  state: PendingState;
  job_id: string;
  modalities: string[] | null;
  body_part: string | null;
  n_images: number | null;
  report_present: boolean;
  review_flags: string[];
  findings_count: number;
  created_at: string;
  self_review_blocked: boolean;
}

export interface PendingImage {
  image_id: string;
  url: string;
  full_url: string;
  new: boolean;
  modality: string | null;
  ocr_regions: number | null;
}

export interface AppendPreview {
  record: { json: Record<string, unknown>; csv_header: string; csv_row: string };
  images: { json: Record<string, unknown>[]; csv_header: string; csv_rows: string[] };
  filled_at_approval: string[];
}

export interface PendingDetail {
  record_id: string;
  version: number;
  state: PendingState;
  job_id: string;
  review_flags: string[];
  findings: unknown[];
  banners: string[];
  no_report: boolean;
  banner_text: string | null;
  hold_reason: string | null;
  review_mode: string;
  self_review_blocked: boolean;
  viewed_full: string[];
  centre_decision: { decision: "accepted" | null; decided_at: string | null };
  face_in_scan: boolean;
  required_checks: { code: string; label: string }[];
  note_required: boolean;
  full_view_required: boolean;
  finding_category_prefill: string | null;
  preview_url: string;
  images: PendingImage[];
  report: { present: boolean; text: string | null; source_format: string | null; extraction: string | null };
  append_preview: AppendPreview;
}

export interface Option {
  code: string;
  label: string;
}

export interface ReviewOptions {
  reject_reasons: Option[];
  exclude_reasons: Option[];
  finding_categories: Option[];
}

export interface BatchResult {
  finalised: number;
  failed: number;
  results: { record_id: string; status: string; code?: string; message?: string; finding_category?: string }[];
}

export type Checks = Record<string, boolean>;

export const listPending = (state?: string | null) => get<PendingItem[]>("/api/pending", { state });
export const getPending = (rid: string) => get<PendingDetail>(`/api/pending/${rid}`);
export const getReviewOptions = () => get<ReviewOptions>("/api/pending/options");

export const approveRecord = (rid: string, version: number, finding_category: string, checks: Checks, note: string) =>
  post<{ status: string }>(`/api/pending/${rid}/approve`, { version, finding_category, checks, note: note || null });

export const rejectRecord = (rid: string, version: number, reason_code: string, note: string) =>
  post<{ status: string }>(`/api/pending/${rid}/reject`, { version, reason_code, note: note || null });

export const excludeRecord = (rid: string, version: number, reason_code: string, note: string) =>
  post<{ status: string }>(`/api/pending/${rid}/exclude`, { version, reason_code, note: note || null });

export const centreDecision = (rid: string, version: number, decision: "accept" | "exclude", note: string, password: string) =>
  post<{ status: string }>(`/api/pending/${rid}/centre-decision`, { version, decision, note, password });

export const viewerLink = (rid: string) => post<{ url: string }>(`/api/pending/${rid}/viewer`);
export const originalLink = (rid: string) => post<{ url: string; folder: string | null }>(`/api/pending/${rid}/original`);

export const approveBatch = (record_ids: string[], finding_category: string | null, checks: Checks, note: string) =>
  post<BatchResult>("/api/pending/approve-batch", { record_ids, finding_category, checks, note: note || null });
