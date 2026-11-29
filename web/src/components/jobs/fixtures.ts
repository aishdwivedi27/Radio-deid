// Test fixtures for the jobs screens: one job summary and the reconciliation.csv the station writes for it.
// Synthetic folder names only (sample-inbox style); the comma and quote test CSV quoting.
import type { FolderCounts, JobDetail } from "../../api/jobs";

const folder = (key: string, over: Partial<FolderCounts>): FolderCounts => ({
  key, found: 0, files: 0, processed: 0, finalised: 0, awaiting_review: 0, auto_qa_failed: 0, skipped: 0,
  errors: 0, not_done: 0, by_reason: {}, images_excluded: 0, with_report: 0, without_report: 0, balanced: true,
  ...over,
});

export const JOB_ID = "J20261129-101500-ab12";

export const NAMES: Record<string, string> = { f1: "DEMO CT, \"chest\"", f2: "DEMO_US", "(root)": "(root)" };

export const SUMMARY: JobDetail = {
  job_id: JOB_ID, status: "finished", source_kind: "folder", done: 5, total: 5,
  counts: { awaiting_review: 3, auto_qa_failed: 1, finalised: 0, excluded: 1, errors: 0, not_done: 0 },
  by_reason: { AGE_UNDER_18: 1 }, reports_found: 3, reports_unmatched: 1, with_report: 3, without_report: 1,
  folders: [
    folder("f1", { found: 3, files: 22, processed: 3, awaiting_review: 2, auto_qa_failed: 1, with_report: 2,
      without_report: 1 }),
    folder("f2", { found: 2, files: 3, processed: 1, awaiting_review: 1, skipped: 1, with_report: 1,
      by_reason: { AGE_UNDER_18: 1 } }),
  ],
  pending_review: [], balanced: true, notice: null, started_by: "u1", created_at: "2026-11-29T10:15:00+05:30",
  started_at: "2026-11-29T10:15:01+05:30", finished_at: "2026-11-29T10:16:00+05:30", error: null,
  cancel_requested: false,
};

const HEAD =
  "folder,studies_found,files_found,processed,finalised,awaiting_review,auto_qa_failed,skipped," +
  "PRE_APPROVAL_REAL_DATA,OUT_OF_DATE_RANGE,NO_CONSENT_AFTER_CUTOFF,OPT_OUT,STAFF_VIP,AGE_UNDER_18,AGE_UNKNOWN," +
  "OB_PELVIC_US,MEDICO_LEGAL,SENSITIVE_REFERRAL,FACE_BEARING,images_excluded,errors,balanced,with_report," +
  "without_report,notes,not_done";

export const RECONCILIATION_CSV = [
  HEAD,
  '"DEMO CT, ""chest""",3,22,3,0,2,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,yes,2,1,,0',
  "DEMO_US,2,3,1,0,1,0,1,0,0,0,0,0,1,0,0,0,0,0,0,0,yes,1,0,,0",
  "TOTAL,5,25,4,0,3,1,1,0,0,0,0,0,1,0,0,0,0,0,0,0,yes,3,1,,0",
  "",
].join("\r\n");
