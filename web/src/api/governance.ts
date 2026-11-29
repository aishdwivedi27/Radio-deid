// Custodian governance (SPEC §4, §13, §14): ethics approval, patient lists, licensees, re-identification
// tests, breaches, release configuration and the EC annual report. Staff-entered data, IDs and counts only.
import { buildUrl, get, post, put, request } from "./http";

export interface Approval {
  approval_id: number;
  committee_name: string;
  approval_ref: string;
  protocol_version: string;
  approval_date: string;
  expiry_date: string;
  archive_start: string;
  waiver_cutoff: string;
  cohort_cap: number;
  cap_unit: "images" | "studies";
  notice_start: string;
  optout_window_days: number;
  legal_opinion: boolean;
  legal_opinion_date: string | null;
  active: boolean;
  created_at: string;
  created_by: string;
  ec_amendment_refs: string[];
}

export interface EthicsView {
  preapproval: boolean;
  active: Approval | null;
  history: Approval[];
  usage: { studies: number; images: number };
}

export type ApprovalInput = Omit<Approval, "approval_id" | "active" | "created_at" | "created_by"> & { password: string };

export const LIST_TYPES = ["OPT_OUT", "STAFF_VIP", "MEDICO_LEGAL", "CONSENT"] as const;
export interface ListVersion {
  list_version: number;
  list_type: string;
  rows: number;
  matched: number;
  importer_id: string;
  imported_at: string;
}
export interface ListsView {
  versions: ListVersion[];
  last_import: Record<string, string | null>;
}

export const LICENSEE_TYPES = ["licensee", "annotator", "reid_tester"] as const;
export const CHANNELS = ["marketplace", "direct", "custom"] as const;
export interface LicenseeInput {
  legal_name: string;
  type: string;
  channel: string;
  purpose: string;
  dac_approval_ref: string | null;
  dac_approval_date: string | null;
  ec_notified_date: string | null;
  licence_ref: string | null;
  licence_start: string | null;
  licence_expiry: string | null;
  confidentiality_date: string | null;
  deletion_certificate_date: string | null;
}
export interface Licensee extends LicenseeInput {
  id: string;
  created_at: string;
  updated_at: string | null;
  licence_status: "no_licence" | "expired" | "expiring" | "active";
  days_to_expiry: number | null;
  first_release_at: string | null;
}

export interface ReidInput {
  modality: string;
  tester: string;
  tested_on: string;
  method: string;
  cases_attempted: number;
  cases_reidentified: number;
  notes: string;
  release_id: string | null;
}
export interface ReidTest extends ReidInput {
  id: number;
  result: "pass" | "fail";
  recorded_by: string;
  recorded_at: string;
}
export interface ReidView {
  items: ReidTest[];
  by_modality: Record<string, { result: string; test_id: number; tested_on: string }>;
}

export interface Breach {
  id: number;
  discovered_at: string;
  description: string;
  ec_notified_at: string | null;
  statutory_notes: string;
  closed_at: string | null;
  affected: { release_ids?: string[]; licensee_ids?: string[] };
  state: "open" | "closed";
  hours_left: number | null;
  overdue: boolean;
  releases_paused: boolean;
}
export interface BreachInput {
  discovered_at: string;
  description: string;
  affected_release_ids: string[];
  affected_licensee_ids: string[];
  statutory_notes: string;
}

export interface ReleaseConfig {
  k_min: number;
  optout_freshness_days: number;
  review_mode: string;
}

export const getEthics = () => get<EthicsView>("/api/ethics/approval");
export const recordApproval = (a: ApprovalInput) =>
  post<{ approval_id: number; preapproval: boolean }>("/api/ethics/approval", a);

export const getLists = () => get<ListsView>("/api/lists");
// The file goes to the station as it is; the station turns each UHID into a patient code at once and never
// stores or returns the raw IDs (CLAUDE.md rule 13). The screen never shows the file's contents.
export const importList = (listType: string, file: Blob) =>
  request<{ list_version: number; withdrawn: number }>("POST", `/api/lists/${listType}`, { raw: file, contentType: "text/csv" });

export const listLicensees = () => get<{ items: Licensee[]; reminders: unknown[] }>("/api/licensees");
export const createLicensee = (id: string, l: LicenseeInput) => post<Licensee>("/api/licensees", { id, ...l });
export const updateLicensee = (id: string, l: LicenseeInput) => put<Licensee>(`/api/licensees/${id}`, l);

export const listReidTests = () => get<ReidView>("/api/reid-tests");
export const recordReidTest = (t: ReidInput) => post<ReidTest>("/api/reid-tests", t);

export const listBreaches = () => get<{ items: Breach[]; releases_paused: boolean }>("/api/breaches");
export const openBreach = (b: BreachInput) => post<Breach>("/api/breaches", b);
export const markEcNotified = (id: number) => post<Breach>(`/api/breaches/${id}/ec-notified`, {});
export const closeBreach = (id: number, statutory_notes: string | null) =>
  post<Breach>(`/api/breaches/${id}/close`, { statutory_notes });
export const pauseReleases = (id: number, paused: boolean) => post<Breach>(`/api/breaches/${id}/pause`, { paused });

export const getReleaseConfig = () => get<ReleaseConfig>("/api/settings/release");
export const putReleaseConfig = (k_min: number, optout_freshness_days: number) =>
  put<ReleaseConfig>("/api/settings/release", { k_min, optout_freshness_days });

export const ecReportUrl = (from: string, to: string) => buildUrl("/api/reports/ec-annual", { from, to });
