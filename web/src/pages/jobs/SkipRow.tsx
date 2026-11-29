import { useState } from "react";
import { verifySkip, type ExclusionRow } from "../../api/jobs";
import { Notice } from "../../components/common/Notice";

export const FREE_TEXT_WARNING = "Do not type names, ID numbers, dates of birth or other identifiers in this note.";

// One skipped study: where it is, why the screen skipped it, and the confirm / wrong-skip decision (audited
// with the study key, rule and result only; the note stays in secure/).
export function SkipRow({ jobId, row }: { jobId: string; row: ExclusionRow }) {
  const [note, setNote] = useState("");
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const noteId = `note-${row.study_key.slice(0, 12)}`;
  const paths = row.open_path.length ? row.open_path : row.source_path.split(";").filter(Boolean);

  async function decide(result: "confirmed" | "wrong_skip") {
    setError(null);
    try {
      await verifySkip(jobId, row.study_key, result, note.trim());
      setDone(result === "confirmed" ? "Recorded: the skip was right." : "Recorded: wrong skip.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <section className="card skip-row" aria-label={`Skipped study ${row.study_key.slice(0, 12)}`}>
      <h2>
        {row.rule_id} <span className="hint">{row.reason}</span>
      </h2>
      <p>
        {row.modality || "Unknown modality"} · {row.file_count} file(s){row.evidence ? ` · ${row.evidence}` : ""}
      </p>
      <p className="label">{row.open_path.length ? "Open in your DICOM viewer:" : "Folder in the upload:"}</p>
      <ul className="skip-paths mono">
        {paths.map((p) => (
          <li key={p}>{p}</li>
        ))}
      </ul>
      {!row.open_path.length ? <p className="hint">Upload jobs keep no copy after the job ends.</p> : null}
      <div className="field">
        <label htmlFor={noteId}>Note (optional)</label>
        <textarea id={noteId} rows={2} maxLength={1000} value={note} aria-describedby={`${noteId}-hint`}
          onChange={(e) => setNote(e.target.value)} disabled={done !== null} />
        <span id={`${noteId}-hint`} className="hint">{FREE_TEXT_WARNING}</span>
      </div>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      {done ? (
        <Notice tone="ok">{done}</Notice>
      ) : (
        <div className="actions">
          <button type="button" className="btn" onClick={() => decide("confirmed")}>Skip was right</button>
          <button type="button" className="btn btn-danger" onClick={() => decide("wrong_skip")}>Wrong skip</button>
        </div>
      )}
    </section>
  );
}
