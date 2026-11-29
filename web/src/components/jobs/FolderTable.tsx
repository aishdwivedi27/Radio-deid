import type { FolderRow } from "./folderRows";

interface Props {
  jobId: string;
  rows: FolderRow[];
  canSkips: boolean; // Custodian, Reviewer: skipped counts open the skip spot-check
  canReview: boolean; // review counts open the review queue
}

function CountLink({ n, href }: { n: number; href: string | null }) {
  return href && n > 0 ? <a href={href}>{n}</a> : <>{n}</>;
}

// Per-folder table (SPEC §6.4, TR-ELIG-14, TR-ELIG-15). Folder names are shown here only, never logged.
export function FolderTable({ jobId, rows, canSkips, canReview }: Props) {
  const skips = canSkips ? `#/jobs/${jobId}/skips` : null;
  const review = canReview ? "#/review" : null;
  const qaFailed = canReview ? "#/review?status=auto_qa_failed" : null;
  return (
    <div className="table-wrap">
      <table className="folder-table">
        <caption className="visually-hidden">Studies by input folder</caption>
        <thead>
          <tr>
            <th scope="col">Folder</th>
            <th scope="col" className="num">Found</th>
            <th scope="col" className="num">Processed</th>
            <th scope="col" className="num">Awaiting review</th>
            <th scope="col" className="num">Auto-QA failed</th>
            <th scope="col" className="num">Skipped</th>
            <th scope="col" className="num">Errors</th>
            <th scope="col" className="num">With report</th>
            <th scope="col" className="num">Without report</th>
            <th scope="col">Balanced</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.folder} className={r.total ? "row-total" : undefined}>
              <th scope="row" className="folder-name">{r.folder}</th>
              <td className="num">{r.found}</td>
              <td className="num">{r.processed}</td>
              <td className="num"><CountLink n={r.awaiting_review} href={review} /></td>
              <td className="num"><CountLink n={r.auto_qa_failed} href={qaFailed} /></td>
              <td className="num"><CountLink n={r.skipped} href={skips} /></td>
              <td className="num">{r.errors}</td>
              <td className="num">{r.with_report}</td>
              <td className="num">{r.without_report}</td>
              <td>
                {r.balanced ? (
                  <span className="chip chip-ok">✓ balanced</span>
                ) : (
                  <span className="chip chip-bad">✗ not balanced</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
