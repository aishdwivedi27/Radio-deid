import { useState } from "react";
import { uploadJob, type UploadItem } from "../../api/jobs";
import { navigate } from "../../app/router";
import { formatBytes, merge, stripSingleRoot, totalBytes } from "../../components/jobs/collectFiles";
import { DropZone } from "../../components/jobs/DropZone";
import { Notice } from "../../components/common/Notice";

// Upload job: files go straight into the station's staging area and are deleted when the job ends (SPEC §5.1).
export function UploadPanel() {
  const [items, setItems] = useState<UploadItem[]>([]);
  const [sent, setSent] = useState<[number, number] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = sent !== null;

  async function start() {
    setError(null);
    setSent([0, totalBytes(items)]);
    try {
      const job = await uploadJob(items, (done, total) => setSent([done, total || totalBytes(items)]));
      navigate(`/jobs/${job.job_id}`);
    } catch (err) {
      setSent(null);
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <section aria-labelledby="upload-h" className="card section">
      <h2 id="upload-h">Upload files</h2>
      <DropZone disabled={busy} onAdd={(added) => setItems((cur) => stripSingleRoot(merge(cur, added)))} />
      {items.length ? (
        <p className="file-summary">
          {items.length} file{items.length === 1 ? "" : "s"}, {formatBytes(totalBytes(items))}, in{" "}
          {new Set(items.map((i) => (i.path.includes("/") ? i.path.split("/")[0] : "(root)"))).size} folder(s).
        </p>
      ) : null}
      {sent ? (
        <div>
          <progress className="job-progress" max={Math.max(sent[1], 1)} value={sent[0]} aria-label="Upload progress" />
          <p className="hint" aria-live="polite">
            Uploading {formatBytes(sent[0])} of {formatBytes(sent[1])}…
          </p>
        </div>
      ) : null}
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <div className="actions">
        <button type="button" className="btn" disabled={busy || !items.length} onClick={start}>
          Upload and run
        </button>
        <button type="button" className="btn btn-secondary" disabled={busy || !items.length} onClick={() => setItems([])}>
          Clear
        </button>
      </div>
    </section>
  );
}
