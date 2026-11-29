import { listJobs } from "../../api/jobs";
import { useSession } from "../../app/session";
import { formatWhen } from "../../components/common/format";
import { ErrorNotice } from "../../components/common/Notice";
import { StatusChip } from "../../components/common/StatusChip";
import { useApi } from "../../hooks/useApi";

// Jobs: Operators see their own; Admins, the Custodian and Reviewers see all (IDs, status and counts only).
export function JobsListPage() {
  const { can } = useSession();
  const jobs = useApi(listJobs);
  const rows = jobs.data ?? [];
  return (
    <>
      <div className="page-head">
        <h1>Jobs</h1>
        {can("jobs.run") ? <a className="btn" href="#/jobs/new">New job</a> : null}
      </div>
      <ErrorNotice error={jobs.error} />
      {jobs.loading && !jobs.data ? <p className="hint">Loading…</p> : null}
      {jobs.data && !rows.length ? <p className="hint">No jobs yet.</p> : null}
      {rows.length ? (
        <div className="table-wrap card">
          <table>
            <caption className="visually-hidden">Jobs, newest first</caption>
            <thead>
              <tr>
                <th scope="col">Job</th>
                <th scope="col">Source</th>
                <th scope="col">Status</th>
                <th scope="col" className="num">Studies</th>
                <th scope="col" className="num">Awaiting review</th>
                <th scope="col" className="num">Skipped</th>
                <th scope="col" className="num">Errors</th>
                <th scope="col">Started</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((j) => (
                <tr key={j.job_id}>
                  <td><a className="mono" href={`#/jobs/${j.job_id}`}>{j.job_id}</a></td>
                  <td>{j.source_kind === "upload" ? "Upload" : "Folder"}</td>
                  <td><StatusChip status={j.status} /></td>
                  <td className="num">{j.done} / {j.total}</td>
                  <td className="num">{j.counts.awaiting_review}</td>
                  <td className="num">{j.counts.excluded}</td>
                  <td className="num">{j.counts.errors}</td>
                  <td>{formatWhen(j.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}
