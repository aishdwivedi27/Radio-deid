import type { LogLine } from "../../hooks/jobEvents";

// Per-record live log: record IDs, outcomes and counts only (never a file or folder name).
export function JobLog({ lines }: { lines: LogLine[] }) {
  return (
    <section aria-label="Record log" className="card section">
      <h2>Record log</h2>
      {lines.length ? (
        <ol className="job-log mono" aria-live="polite" aria-relevant="additions">
          {lines.map((l) => (
            <li key={`${l.seq}-${l.text}`} className={`log-${l.tone}`}>
              {l.text}
            </li>
          ))}
        </ol>
      ) : (
        <p className="hint">No records yet.</p>
      )}
    </section>
  );
}
