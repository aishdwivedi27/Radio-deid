import { useState } from "react";
import { ecReportUrl } from "../../api/governance";

const iso = (d: Date) => d.toISOString().slice(0, 10);

// EC annual report (SPEC §14): a zip with ec_annual.csv and ec_annual.md for the chosen dates (inclusive),
// IDs and counts only. The download is audited (export.created). Custodian and Auditor.
export function EcReportForm() {
  const today = new Date();
  const yearAgo = new Date(today);
  yearAgo.setFullYear(today.getFullYear() - 1);
  yearAgo.setDate(yearAgo.getDate() + 1);
  const [from, setFrom] = useState(iso(yearAgo));
  const [to, setTo] = useState(iso(today));
  const bad = !from || !to || from > to;
  return (
    <section className="card section" aria-labelledby="ec-h">
      <h2 id="ec-h">EC annual report</h2>
      <p className="hint">Releases, suppression, withdrawals, breaches, rule versions and key events for the ethics committee. IDs and counts only.</p>
      <div className="filters">
        <div className="field">
          <label htmlFor="ec-from">From</label>
          <input id="ec-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="ec-to">To</label>
          <input id="ec-to" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </div>
        <div className="filter-actions">
          <a className="btn" aria-disabled={bad} href={bad ? undefined : ecReportUrl(from, to)} download>Download report (zip)</a>
        </div>
      </div>
      {from > to ? <p className="hint" role="alert">From is after To.</p> : null}
    </section>
  );
}
