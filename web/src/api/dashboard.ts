// GET /api/dashboard: IDs and counts only; sections are null when the role may not see them.
import { get } from "./http";

export interface JobBrief {
  job_id: string;
  source_kind: "folder" | "upload";
  status: string;
  created_at: string;
  finished_at: string | null;
  done: number;
  total: number;
}

export interface Dashboard {
  counts: { awaiting_review: number; auto_qa_failed: number; rejected: number; finalised_today: number };
  running_job: JobBrief | null;
  recent_jobs: JobBrief[] | null;
  breaches: {
    open_breaches: { breach_id: number; ec_notified: boolean; hours_left: number | null }[];
    releases_paused: boolean;
  } | null;
  licence_expiries: { licensee_id: string; licence_expiry: string; expired: boolean }[] | null;
}

export const getDashboard = () => get<Dashboard>("/api/dashboard");
