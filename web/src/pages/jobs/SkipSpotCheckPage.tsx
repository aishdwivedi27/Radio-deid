import { exclusionsUrl, getExclusions } from "../../api/jobs";
import { ErrorNotice, Notice } from "../../components/common/Notice";
import "../../components/jobs/jobs.css";
import { useApi } from "../../hooks/useApi";
import { SkipRow } from "./SkipRow";

// Skip spot-check (SPEC §6.4, TR-ELIG-11, TR-ELIG-13), Custodian and Reviewer only. Source paths can hold
// patient names: they are shown on this screen only and never copied into logs, audit events or exports.
export function SkipSpotCheckPage({ jobId }: { jobId: string }) {
  const list = useApi(() => getExclusions(jobId), [jobId]);
  const rows = list.data?.rows ?? [];
  return (
    <>
      <div className="page-head">
        <h1>Skip spot-check</h1>
        <a href={`#/jobs/${jobId}`}>
          ← Job <span className="mono">{jobId}</span>
        </a>
      </div>
      <Notice tone="warn">
        This screen shows original folder and file names. Do not copy them into notes, e-mail or other files.
      </Notice>
      <ErrorNotice error={list.error} />
      {list.data && !rows.length ? <p className="hint">This job skipped no studies.</p> : null}
      {rows.map((row) => (
        <SkipRow key={row.study_key} jobId={jobId} row={row} />
      ))}
      {rows.length ? (
        <div className="actions">
          <a className="btn btn-secondary" href={exclusionsUrl(jobId)} download={`exclusions_${jobId}.csv`}>
            Download exclusions.csv
          </a>
        </div>
      ) : null}
    </>
  );
}
