import { exclusionsUrl, getReconciliation, reconciliationUrl } from "../../api/jobs";
import { useSession } from "../../app/session";
import { ErrorNotice } from "../../components/common/Notice";
import { rowsFromCsv } from "../../components/jobs/folderRows";
import { FolderTable } from "../../components/jobs/FolderTable";
import "../../components/jobs/jobs.css";
import { useApi } from "../../hooks/useApi";

// Custodian and Reviewer: the job's reconciliation.csv as the per-folder table, the CSV downloads and the
// skip spot-check link (SPEC §6.4). The CSV is written when the job ends.
export function ReconciliationView({ jobId }: { jobId: string }) {
  const { can } = useSession();
  const csv = useApi(() => getReconciliation(jobId), [jobId]);
  return (
    <>
      <div className="page-head">
        <h1>
          Job <span className="mono">{jobId}</span>
        </h1>
      </div>
      <ErrorNotice error={csv.error} />
      <section aria-labelledby="recon-h" className="card section">
        <h2 id="recon-h">Reconciliation by folder</h2>
        {csv.data ? (
          <FolderTable jobId={jobId} rows={rowsFromCsv(csv.data)} canSkips canReview={can("pending.view")} />
        ) : (
          <p className="hint">{csv.loading ? "Loading…" : "No reconciliation yet."}</p>
        )}
        <div className="actions">
          <a className="btn btn-secondary" href={reconciliationUrl(jobId)} download={`reconciliation_${jobId}.csv`}>
            Download reconciliation.csv
          </a>
          <a className="btn btn-secondary" href={exclusionsUrl(jobId)} download={`exclusions_${jobId}.csv`}>
            Download exclusions.csv
          </a>
          <a className="btn" href={`#/jobs/${jobId}/skips`}>Skip spot-check</a>
        </div>
      </section>
    </>
  );
}
