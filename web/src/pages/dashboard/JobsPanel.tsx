import type { JobBrief } from "../../api/dashboard";
import { formatWhen } from "../../components/common/format";
import { StatusChip } from "../../components/common/StatusChip";

// The running job (with progress) and the five most recent jobs the user may see.
export function JobsPanel({ running, recent }: { running: JobBrief | null; recent: JobBrief[] }) {
  return (
    <section aria-label="Jobs" className="card section">
      <h2>Jobs</h2>
      {running ? (
        <p>
          Running:{" "}
          <a href={`#/jobs/${running.job_id}`} className="mono">
            {running.job_id}
          </a>{" "}
          <StatusChip status={running.status} />{" "}
          <progress max={Math.max(running.total, 1)} value={running.done} aria-label="Job progress" /> {running.done}{" "}
          of {running.total} studies
        </p>
      ) : (
        <p className="hint">No job is running.</p>
      )}
      {recent.length ? (
        <div className="table-wrap">
          <table>
            <caption className="visually-hidden">Recent jobs</caption>
            <thead>
              <tr>
                <th scope="col">Job</th>
                <th scope="col">Source</th>
                <th scope="col">Status</th>
                <th scope="col" className="num">
                  Studies
                </th>
                <th scope="col">Started</th>
              </tr>
            </thead>
            <tbody>
              {recent.map((j) => (
                <tr key={j.job_id}>
                  <td>
                    <a href={`#/jobs/${j.job_id}`} className="mono">
                      {j.job_id}
                    </a>
                  </td>
                  <td>{j.source_kind === "upload" ? "Upload" : "Folder"}</td>
                  <td>
                    <StatusChip status={j.status} />
                  </td>
                  <td className="num">
                    {j.done} / {j.total}
                  </td>
                  <td>{formatWhen(j.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="hint">No jobs yet.</p>
      )}
    </section>
  );
}
