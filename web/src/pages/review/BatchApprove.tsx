import { useState, type FormEvent } from "react";
import { approveBatch, getReviewOptions, type BatchResult, type PendingItem } from "../../api/review";
import { Notice } from "../../components/common/Notice";
import { useApi } from "../../hooks/useApi";

const FACE = new Set(["CT", "MR"]);

// Batch approval of unflagged records (SPEC §6.3). The ticks apply to each record's own requirements; with no
// category chosen, each record uses the category suggested from its report (an image-only record then fails).
export function BatchApprove({ rows, onDone }: { rows: PendingItem[]; onDone: (r: BatchResult) => void }) {
  const options = useApi(getReviewOptions);
  const needFace = rows.some((r) => (r.modalities ?? []).some((m) => FACE.has(m.toUpperCase())));
  const [sensitive, setSensitive] = useState(false);
  const [face, setFace] = useState(false);
  const [category, setCategory] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ready = sensitive && (!needFace || face) && !busy;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const checks = { no_sensitive_context: sensitive, ...(needFace ? { no_face_visible: face } : {}) };
      onDone(await approveBatch(rows.map((r) => r.record_id), category || null, checks, ""));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card section" onSubmit={submit} aria-labelledby="batch-h">
      <h2 id="batch-h">Approve {rows.length} selected</h2>
      <label className="check">
        <input type="checkbox" checked={sensitive} onChange={(e) => setSensitive(e.target.checked)} />
        No recognisable person, medico-legal or sensitive context noticed (in every selected record)
      </label>
      {needFace ? (
        <label className="check">
          <input type="checkbox" checked={face} onChange={(e) => setFace(e.target.checked)} />
          No face visible (CT and MR records)
        </label>
      ) : null}
      <div className="field">
        <label htmlFor="batch-cat">Finding category</label>
        <select id="batch-cat" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">Each record's suggestion from its report</option>
          {(options.data?.finding_categories ?? []).map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
        </select>
      </div>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <button className="btn" type="submit" disabled={!ready}>{busy ? "Approving…" : `Approve ${rows.length}`}</button>
    </form>
  );
}

export function BatchOutcome({ result }: { result: BatchResult }) {
  return (
    <div aria-live="polite">
      <Notice tone={result.failed ? "warn" : "ok"}>
        {result.finalised} finalised, {result.failed} not approved.
      </Notice>
      {result.failed ? (
        <ul>
          {result.results.filter((r) => r.status !== "finalised").map((r) => (
            <li key={r.record_id}><span className="mono">{r.record_id}</span>: {r.message}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
