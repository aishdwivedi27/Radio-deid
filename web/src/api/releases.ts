// Releases, re-identification samples and catalogues, always through the gate G1-G11 (SPEC §13.3-§13.7).
import { get, post } from "./http";

export const EXPORT_TYPES = ["release", "reid_sample", "catalogue"] as const;
export type ExportType = (typeof EXPORT_TYPES)[number];
export const COHORT_KEYS = ["modality", "body_part", "age_band", "sex", "finding_category", "year_from", "year_to"] as const;

export interface GateResult {
  check: string;
  result: "pass" | "fail" | "n/a";
  reason: string;
}

export interface GateCounts {
  records: number;
  small_group_suppressed: number;
  withdrawn_excluded: number;
}

export interface ReleaseItem {
  release_id: string;
  export_type: ExportType;
  licensee_id: string;
  channel: string;
  state: "packaging" | "complete" | "failed";
  record_count: number | null;
  image_count: number | null;
  zip_sha256: string | null;
  created_by: string;
  created_at: string;
  completed_at: string | null;
  failure: Record<string, unknown> | null;
}

export interface ReleaseDetail extends ReleaseItem {
  gate: GateResult[];
  manifest: Record<string, unknown> | null;
  cohort_filter: Record<string, unknown>;
  records: { record_id: string; version: number }[];
}

export interface NewRelease {
  export_type: ExportType;
  licensee_id: string;
  record_ids?: string[];
  filter?: Record<string, string | number> | null;
  sample_size?: number;
  modality?: string;
}

export const listReleases = () => get<ReleaseItem[]>("/api/releases");
export const getRelease = (id: string) => get<ReleaseDetail>(`/api/releases/${id}`);
export const createRelease = (r: NewRelease) =>
  post<{ release_id: string; state: string; zip_sha256: string }>("/api/releases", r);
export const releaseZipUrl = (id: string) => `/api/releases/${id}/download`;
