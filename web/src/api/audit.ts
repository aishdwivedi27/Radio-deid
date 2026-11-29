// Hash-chained audit log: filtered list, chain verification and CSV export (SPEC §8). Custodian and Auditor.
import { buildUrl, get } from "./http";

export interface AuditEvent {
  id: number;
  ts: string;
  user_id: string | null;
  username: string | null;
  action: string;
  target_type: string;
  target_id: string;
  details_json: string;
  prev_hash: string;
  hash: string;
}

export interface ChainStatus {
  ok: boolean;
  checked: number;
  first_bad_id: number | null;
}

export const AUDIT_KEYS = ["from", "to", "user_id", "action", "target_type", "target_id"] as const;
export type AuditFilters = Partial<Record<(typeof AUDIT_KEYS)[number], string>>;
export const PAGE = 100;

export const listAudit = (f: AuditFilters, offset: number) => get<AuditEvent[]>("/api/audit", { ...f, limit: PAGE, offset });
export const verifyChain = () => get<ChainStatus>("/api/audit/verify");
export const auditCsvUrl = (f: AuditFilters) => buildUrl("/api/audit/export.csv", f);
