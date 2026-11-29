import { useState, type FormEvent } from "react";
import { AUDIT_KEYS, auditCsvUrl, listAudit, PAGE, verifyChain, type AuditEvent, type AuditFilters } from "../../api/audit";
import { buildUrl } from "../../api/http";
import { navigate, useLocation } from "../../app/router";
import { formatWhen } from "../../components/common/format";
import { ErrorNotice, Notice } from "../../components/common/Notice";
import { EcReportForm } from "../../components/governance/EcReportForm";
import "../../components/records/records.css";
import { useApi } from "../../hooks/useApi";

const LABELS: Record<(typeof AUDIT_KEYS)[number], string> = {
  from: "From", to: "To", user_id: "User ID", action: "Action", target_type: "Target type", target_id: "Target ID",
};

export function auditFilters(query: URLSearchParams): AuditFilters {
  const f: AuditFilters = {};
  for (const k of AUDIT_KEYS) if (query.get(k)) f[k] = query.get(k) ?? undefined;
  return f;
}

// Audit log (SPEC §8): filters kept in the URL, the hash-chain verification status, 100 events a page and the
// CSV export of the filtered events. Events carry IDs, codes and counts only.
export function AuditPage() {
  const { query } = useLocation();
  const filters = auditFilters(query);
  const offset = Number(query.get("offset") ?? 0) || 0;
  const key = `${new URLSearchParams(filters as Record<string, string>).toString()}|${offset}`;
  const events = useApi(() => listAudit(filters, offset), [key]);
  const chain = useApi(verifyChain);
  const go = (f: AuditFilters, off = 0) => navigate(buildUrl("/audit", { ...f, offset: off || undefined }));
  return (
    <>
      <div className="page-head">
        <h1>Audit log</h1>
        <span className="actions">
          <a className="btn btn-secondary" href={auditCsvUrl(filters)} download>Export CSV</a>
        </span>
      </div>
      {chain.data ? (
        <Notice tone={chain.data.ok ? "ok" : "bad"}>
          {chain.data.ok ? `Hash chain verified: ${chain.data.checked} events, no break.`
            : `Hash chain broken at event ${chain.data.first_bad_id} (${chain.data.checked} checked). Report this to the Custodian.`}
        </Notice>
      ) : <ErrorNotice error={chain.error} />}
      <AuditFilterForm key={key} value={filters} onApply={(f) => go(f)} />
      <ErrorNotice error={events.error} />
      {events.data && !events.data.length ? <p className="hint">No events match.</p> : null}
      {events.data?.length ? <AuditTable events={events.data} /> : null}
      <nav className="pager" aria-label="Pages">
        <button type="button" className="btn btn-secondary" disabled={offset <= 0} onClick={() => go(filters, Math.max(0, offset - PAGE))}>Newer</button>
        <span>Events {offset + 1}–{offset + (events.data?.length ?? 0)}</span>
        <button type="button" className="btn btn-secondary" disabled={(events.data?.length ?? 0) < PAGE} onClick={() => go(filters, offset + PAGE)}>Older</button>
      </nav>
      <EcReportForm />
    </>
  );
}

function AuditFilterForm({ value, onApply }: { value: AuditFilters; onApply: (f: AuditFilters) => void }) {
  const [draft, setDraft] = useState<AuditFilters>(value);
  const submit = (e: FormEvent) => { e.preventDefault(); onApply(draft); };
  return (
    <form className="card section filters" onSubmit={submit} role="search" aria-label="Filter audit events">
      {AUDIT_KEYS.map((k) => (
        <div className="field" key={k}>
          <label htmlFor={`a-${k}`}>{LABELS[k]}</label>
          <input id={`a-${k}`} type={k === "from" || k === "to" ? "date" : "text"} value={draft[k] ?? ""}
            onChange={(e) => setDraft((d) => ({ ...d, [k]: e.target.value }))} />
        </div>
      ))}
      <div className="filter-actions">
        <button type="submit" className="btn">Apply</button>
        <button type="button" className="btn btn-secondary" onClick={() => { setDraft({}); onApply({}); }}>Clear</button>
      </div>
    </form>
  );
}

function AuditTable({ events }: { events: AuditEvent[] }) {
  return (
    <div className="table-wrap card">
      <table>
        <caption className="visually-hidden">Audit events, newest first</caption>
        <thead>
          <tr>
            <th scope="col" className="num">#</th>
            <th scope="col">When</th>
            <th scope="col">User</th>
            <th scope="col">Action</th>
            <th scope="col">Target</th>
            <th scope="col">Details</th>
            <th scope="col">Hash</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.id}>
              <td className="num">{e.id}</td>
              <td>{formatWhen(e.ts)}</td>
              <td>{e.username ?? e.user_id ?? "system"}</td>
              <td className="mono">{e.action}</td>
              <td className="mono">{e.target_type}:{e.target_id}</td>
              <td className="mono details">{e.details_json === "{}" ? "" : e.details_json}</td>
              <td className="mono" title={e.hash}>{e.hash.slice(0, 10)}…</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
