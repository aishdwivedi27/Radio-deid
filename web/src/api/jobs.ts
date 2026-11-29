// Jobs (SPEC §2, §6.4, §6.5, §7): start by folder or upload, watch, cancel; skip list and reconciliation.
// Responses carry IDs, folder keys and counts. Folder names come only from /folders (job owner, Admin) and the
// skip list (Custodian, Reviewer); they are shown on screen and never logged.
import { get, getText, post, upload } from "./http";

export type JobStatus =
  | "uploading" | "queued" | "running" | "cancelling" | "finished" | "reconcile_failed" | "cancelled" | "failed";

export const ACTIVE: readonly string[] = ["uploading", "queued", "running", "cancelling"];

export interface FolderCounts {
  key: string;
  found: number;
  files: number;
  processed: number;
  finalised: number;
  awaiting_review: number;
  auto_qa_failed: number;
  skipped: number;
  errors: number;
  not_done: number;
  by_reason: Record<string, number>;
  images_excluded: number;
  with_report: number;
  without_report: number;
  balanced: boolean;
}

export interface JobCounts {
  awaiting_review: number;
  auto_qa_failed: number;
  finalised: number;
  excluded: number;
  errors: number;
  not_done: number;
}

export interface JobSummary {
  job_id: string;
  status: JobStatus;
  source_kind: "folder" | "upload";
  done: number;
  total: number;
  counts: JobCounts;
  by_reason: Record<string, number>;
  reports_found: number;
  reports_unmatched: number;
  with_report: number;
  without_report: number;
  folders: FolderCounts[];
  pending_review: { record_id: string; version: number; link: string }[];
  balanced: boolean;
  notice: string | null;
}

export interface JobDetail extends JobSummary {
  started_by: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  cancel_requested: boolean;
}

export interface JobListItem {
  job_id: string;
  source_kind: "folder" | "upload";
  status: JobStatus;
  created_at: string;
  finished_at: string | null;
  done: number;
  total: number;
  counts: JobCounts;
}

export interface InputRoot {
  path: string;
  connected: boolean;
}

export interface Started {
  job_id: string;
  status: string;
  source_kind: string;
}

export interface ExclusionRow {
  study_key: string;
  source_path: string;
  file_names: string;
  file_count: string | number;
  modality: string;
  reason: string;
  rule_id: string;
  evidence: string;
  other_matches: string;
  open_path: string[];
}

export interface ExclusionList {
  job_id: string;
  folders: Record<string, string>;
  rows: ExclusionRow[];
}

export const listJobs = () => get<JobListItem[]>("/api/jobs");
export const getJob = (id: string) => get<JobDetail>(`/api/jobs/${id}`);
export const getRoots = () => get<InputRoot[]>("/api/jobs/roots");
export const getFolderNames = (id: string) => get<Record<string, string>>(`/api/jobs/${id}/folders`);
export const startFolder = (path: string) => post<Started>("/api/jobs/folder", { path });
export const cancelJob = (id: string) => post<{ status: string }>(`/api/jobs/${id}/cancel`);
export const getReconciliation = (id: string) => getText(`/api/jobs/${id}/reconciliation.csv`);
export const reconciliationUrl = (id: string) => `/api/jobs/${id}/reconciliation.csv`;
export const exclusionsUrl = (id: string) => `/api/jobs/${id}/exclusions.csv`;
export const eventsUrl = (id: string) => `/api/jobs/${id}/events`;
export const getExclusions = (id: string) => get<ExclusionList>(`/api/jobs/${id}/exclusions`);
export const verifySkip = (id: string, studyKey: string, result: "confirmed" | "wrong_skip", note: string) =>
  post<{ status: string }>(`/api/jobs/${id}/exclusions/${studyKey}/verify`, { result, note });

export interface UploadItem {
  path: string; // relative path inside the upload, e.g. "CT_case/IM0001.dcm"
  file: Blob;
}

// One `path` part, then its `file` part, for every file (the order the server's parser expects).
export function uploadJob(items: UploadItem[], onProgress: (sent: number, total: number) => void) {
  const form = new FormData();
  for (const item of items) {
    form.append("path", item.path);
    form.append("file", item.file, "upload");
  }
  return upload<Started & { files: number; bytes: number }>("/api/jobs/upload", form, onProgress);
}
