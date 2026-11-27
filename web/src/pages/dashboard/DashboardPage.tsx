import { useEffect } from "react";
import { getDashboard, type Dashboard } from "../../api/dashboard";
import { useSession } from "../../app/session";
import { ErrorNotice } from "../../components/common/Notice";
import { useApi } from "../../hooks/useApi";
import { AlertsPanel } from "./AlertsPanel";
import { JobsPanel } from "./JobsPanel";
import { QuickLinks } from "./QuickLinks";

const REFRESH_MS = 10_000;

// Counts for every role; jobs, breaches and licence reminders when the role may see them (IDs only).
export function DashboardPage() {
  const { me } = useSession();
  const { data, error, reload } = useApi(getDashboard);

  useEffect(() => {
    const timer = window.setInterval(reload, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [reload]);

  return (
    <>
      <div className="page-head">
        <h1>Dashboard</h1>
        <span className="hint">Signed in as {me?.username}</span>
      </div>
      <ErrorNotice error={error} />
      {data ? <Counts counts={data.counts} /> : <p className="hint">Loading…</p>}
      {data ? <AlertsPanel data={data} /> : null}
      {data?.recent_jobs ? <JobsPanel running={data.running_job} recent={data.recent_jobs} /> : null}
      <QuickLinks />
    </>
  );
}

function Counts({ counts }: { counts: Dashboard["counts"] }) {
  const { can } = useSession();
  const review = can("pending.view");
  const tiles = [
    { label: "Awaiting review", value: counts.awaiting_review, to: review ? "/review" : null },
    { label: "Auto-QA failed", value: counts.auto_qa_failed, to: review ? "/review?status=auto_qa_failed" : null },
    { label: "Finalised today", value: counts.finalised_today, to: "/records" },
    { label: "Rejected", value: counts.rejected, to: null },
  ];
  return (
    <section aria-label="Record counts" className="grid grid-stats">
      {tiles.map((t) => {
        const inner = (
          <>
            <span className="stat-value">{t.value}</span>
            <span className="stat-label">{t.label}</span>
          </>
        );
        return t.to ? (
          <a key={t.label} className="card stat" href={`#${t.to}`}>
            {inner}
          </a>
        ) : (
          <div key={t.label} className="card stat">
            {inner}
          </div>
        );
      })}
    </section>
  );
}
