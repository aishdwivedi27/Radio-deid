import { useEffect, useState } from "react";
import { ACTIVE, cancelJob, getFolderNames, getJob, type JobDetail } from "../../api/jobs";
import { useSession } from "../../app/session";
import { formatWhen } from "../../components/common/format";
import { ErrorNotice, Notice } from "../../components/common/Notice";
import { StatusChip } from "../../components/common/StatusChip";
import { rowsFromSummary } from "../../components/jobs/folderRows";
import { FolderTable } from "../../components/jobs/FolderTable";
import { JobCounters } from "../../components/jobs/JobCounters";
import { JobLog } from "../../components/jobs/JobLog";
import "../../components/jobs/jobs.css";
import { useApi } from "../../hooks/useApi";
import { useJobEvents } from "../../hooks/useJobEvents";
import { ReconciliationView } from "./ReconciliationView";

// Job progress (SPEC §8): live over SSE for the job's owner and Admins. The Custodian and Reviewer see the
// per-folder table from reconciliation.csv, with links to the skip spot-check.
export function JobProgressPage({ jobId }: { jobId: string }) {
  const { can } = useSession();
  if (!can("jobs.run")) return <ReconciliationView jobId={jobId} />;
  return <LiveJobView jobId={jobId} />;
}

function LiveJobView({ jobId }: { jobId: string }) {
  const { can } = useSession();
  const job = useApi(() => getJob(jobId), [jobId]);
  const names = useApi(() => getFolderNames(jobId), [jobId]);
  const live = useJobEvents(jobId, true);
  const { reload } = job;
  const reloadNames = names.reload;
  useEffect(() => {
    if (live.ended) reload();
  }, [live.ended, reload]);
  useEffect(() => {
    if (live.studies !== null) reloadNames();
  }, [live.studies, reloadNames]);

  const detail = job.data;
  const summary = live.summary ?? detail;
  const status = live.ended && detail ? detail.status : (live.summary?.status ?? detail?.status ?? "queued");
  return (
    <>
      <JobHead jobId={jobId} detail={detail} status={status} onCancelled={reload} />
      <ErrorNotice error={job.error} />
      {live.error ? <Notice tone={live.ended ? "bad" : "warn"}>{live.error}</Notice> : null}
      {summary?.notice ? <Notice tone="warn">{summary.notice}</Notice> : null}
      <JobCounters live={live} done={summary?.done ?? 0} total={summary?.total ?? live.studies ?? 0} />
      {summary ? (
        <section aria-labelledby="folders-h" className="card section">
          <h2 id="folders-h">By folder</h2>
          <FolderTable jobId={jobId} rows={rowsFromSummary(summary, names.data ?? {})}
            canSkips={can("exclusions.view")} canReview={can("pending.view")} />
          {summary.pending_review?.length ? (
            <p className="hint">Already awaiting review (not processed again):{" "}
              {summary.pending_review.map((p) => (
                <a key={p.record_id} className="mono" href={`#/review/${p.record_id}`}>{p.record_id} </a>
              ))}
            </p>
          ) : null}
        </section>
      ) : null}
      <JobLog lines={live.log} />
    </>
  );
}

interface HeadProps {
  jobId: string;
  detail: JobDetail | null;
  status: string;
  onCancelled: () => void;
}

function JobHead({ jobId, detail, status, onCancelled }: HeadProps) {
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canCancel = ACTIVE.includes(status) && status !== "cancelling" && !detail?.cancel_requested;

  async function cancel() {
    setError(null);
    try {
      await cancelJob(jobId);
      setConfirm(false);
      onCancelled();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <div className="page-head">
        <h1>
          Job <span className="mono">{jobId}</span>
        </h1>
        <StatusChip status={status} />
      </div>
      <p className="hint">
        {detail?.source_kind === "upload" ? "Upload" : "Folder"} job · started {formatWhen(detail?.created_at)}
        {detail?.finished_at ? ` · ended ${formatWhen(detail.finished_at)}` : ""}
        {detail?.cancel_requested && ACTIVE.includes(status) ? " · cancel requested" : ""}
      </p>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <div className="actions">
        {canCancel && !confirm ? (
          <button type="button" className="btn btn-danger" onClick={() => setConfirm(true)}>Cancel job</button>
        ) : null}
        {confirm ? (
          <>
            <span>Cancel this job? Records it made that are still awaiting review are removed.</span>
            <button type="button" className="btn btn-danger" onClick={cancel}>Yes, cancel</button>
            <button type="button" className="btn btn-secondary" onClick={() => setConfirm(false)}>Keep running</button>
          </>
        ) : null}
      </div>
    </>
  );
}

