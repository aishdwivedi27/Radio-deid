// Finalised records, record detail, filter choices and downloads (SPEC §5.1, §5.4). Every role may read.
import { buildUrl, get, post } from "./http";

export interface RecordItem {
  record_id: string;
  patient_code: string;
  modalities: string[];
  body_part: string;
  n_images: number;
  report_present: boolean;
  redactions: number;
  text_masked: number;
  finding_category: string | null;
  version: number;
  finalised_at: string | null;
  reviewer_id: string | null;
  withdrawn: boolean;
}

export interface RecordPage {
  items: RecordItem[];
  page: number;
  per_page: number;
  total: number;
  pages: number;
}

// The query keys of GET /api/records; the Records screen keeps the same keys in its URL.
export const FILTER_KEYS = ["q", "modality", "body_part", "from", "to", "reviewer", "has_report",
  "finding_category", "withdrawn", "page"] as const;
export type FilterKey = (typeof FILTER_KEYS)[number];
export type Filters = Partial<Record<FilterKey, string>>;

export interface RecordFacets {
  modalities: string[];
  body_parts: string[];
  finding_categories: { code: string; label: string }[];
  reviewers: { user_id: string; username: string }[];
}

export interface RecordVersion {
  version: number;
  state: string;
  finalised_at: string | null;
  reviewer_id: string | null;
  finding_category: string | null;
  row: Record<string, unknown>;
}

export interface ImageRow {
  image_id: string;
  record_version: number;
  modality: string;
  series_number?: number;
  instance_number?: number;
  rows?: number;
  columns?: number;
  ocr_regions?: number;
  sha256: string;
  [key: string]: unknown;
}

export interface Badge {
  status: "green" | "red" | "withdrawn";
  checks: Record<string, string>;
  findings: { check: string; message: string }[];
}

export interface RecordDetail {
  record_id: string;
  patient_code: string;
  state: string;
  finalised_version: number | null;
  versions: RecordVersion[];
  images: ImageRow[];
  report_text: string | null;
  record_json: Record<string, unknown> | null;
  preview_url: string | null;
  badge: Badge;
}

export type DownloadKind = "records" | "images" | "withdrawals";
export type DownloadFormat = "csv" | "jsonl" | "json";

export const listRecords = (f: Filters) => get<RecordPage>("/api/records", f);
export const getRecord = (rid: string) => get<RecordDetail>(`/api/records/${rid}`);
export const getRecordFacets = () => get<RecordFacets>("/api/records/filters");
export const previewUrl = (rid: string) => `/api/records/${rid}/preview.png`;
export const imageUrl = (rid: string, imageId: string, full = false) =>
  buildUrl(`/api/records/${rid}/image/${imageId}.png`, { full: full || undefined });
export const downloadUrl = (kind: DownloadKind, fmt: DownloadFormat) => `/api/downloads/${kind}.${fmt}`;

export interface DefectWithdrawal {
  record_id: string;
  status: "withdrawn";
  reason: "DEFECT";
  breach: string;
  rows_appended: number;
}
// Custodian only, under an open breach, password typed again (INCIDENT_RUNBOOK Step 4; D-061).
export const withdrawForDefect = (rid: string, breach_id: number, password: string) =>
  post<DefectWithdrawal>(`/api/records/${rid}/withdraw`, { breach_id, password });

// The approved files of a record in the local OHIF viewer (D-073); the original to compare (Reviewer and
// Custodian, D-072): an OHIF local-file link and the input folder, never an original file.
export const recordViewerLink = (rid: string) => post<{ url: string }>(`/api/records/${rid}/viewer`);
export const recordOriginalLink = (rid: string) => post<{ url: string; folder: string | null }>(`/api/records/${rid}/original`);
