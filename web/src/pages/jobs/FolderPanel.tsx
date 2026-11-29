import { useState, type FormEvent } from "react";
import { getRoots, startFolder } from "../../api/jobs";
import { navigate } from "../../app/router";
import { Field } from "../../components/common/Field";
import { ErrorNotice, Notice } from "../../components/common/Notice";
import { useApi } from "../../hooks/useApi";

// Folder job: a folder inside an approved input root, read in place (read-only). A removable drive that is
// not connected gives "Input drive not found" (SPEC §6.5, TR-ING-05).
export function FolderPanel() {
  const roots = useApi(getRoots);
  const [path, setPath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const job = await startFolder(path.trim());
      navigate(`/jobs/${job.job_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  const list = roots.data ?? [];
  const hint = list.length
    ? `Allowed input folders: ${list.map((r) => r.path).join("; ")}`
    : "No input folder is approved yet. An Admin adds them in Admin, Settings.";
  return (
    <section aria-labelledby="folder-h" className="card section">
      <h2 id="folder-h">Run on a folder</h2>
      <ErrorNotice error={roots.error} />
      {list.filter((r) => !r.connected).map((r) => (
        <Notice key={r.path} tone="warn">
          Input drive not found: {r.path}. Connect the approved drive.
        </Notice>
      ))}
      <form onSubmit={submit} noValidate>
        <Field label="Folder path" hint={hint} value={path} spellCheck={false} autoComplete="off"
          onChange={(e) => setPath(e.target.value)} />
        {error ? <Notice tone="bad">{error}</Notice> : null}
        <button className="btn" type="submit" disabled={busy || !path.trim()}>
          {busy ? "Starting…" : "Run"}
        </button>
      </form>
    </section>
  );
}
