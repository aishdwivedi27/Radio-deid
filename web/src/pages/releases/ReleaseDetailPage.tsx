import { getRelease, releaseZipUrl } from "../../api/releases";
import "../../components/admin/admin.css";
import { formatWhen } from "../../components/common/format";
import { ErrorNotice } from "../../components/common/Notice";
import { GateChecklist } from "../../components/releases/GateChecklist";
import { useApi } from "../../hooks/useApi";

// One release: the gate report it passed, the cohort filter, the record versions in it, the manifest and the
// zip with its SHA-256.
export function ReleaseDetailPage({ id }: { id: string }) {
  const rel = useApi(() => getRelease(id), [id]);
  const r = rel.data;
  return (
    <>
      <div className="page-head">
        <h1>Release <span className="mono">{id}</span></h1>
        <span className="actions">
          {r?.state === "complete" ? <a className="btn" href={releaseZipUrl(id)} download>Download package</a> : null}
          <a className="btn btn-secondary" href="#/releases">All releases</a>
        </span>
      </div>
      <ErrorNotice error={rel.error} />
      {r ? (
        <>
          <section className="card section" aria-labelledby="rd-h">
            <h2 id="rd-h">Summary</h2>
            <dl className="form-grid">
              <div><dt>Type</dt><dd>{r.export_type.replace("_", " ")}</dd></div>
              <div><dt>Licensee</dt><dd className="mono">{r.licensee_id} ({r.channel})</dd></div>
              <div><dt>State</dt><dd>{r.state}</dd></div>
              <div><dt>Records / images</dt><dd>{r.record_count ?? "—"} / {r.image_count ?? "—"}</dd></div>
              <div><dt>Created</dt><dd>{formatWhen(r.created_at)}</dd></div>
              <div><dt>Zip SHA-256</dt><dd className="mono details">{r.zip_sha256 ?? "—"}</dd></div>
            </dl>
            {Object.keys(r.cohort_filter ?? {}).length ? <p>Cohort filter: <span className="mono">{JSON.stringify(r.cohort_filter)}</span></p> : null}
          </section>
          {r.gate?.length ? <GateChecklist gate={r.gate} /> : null}
          <section className="card section" aria-labelledby="rr-h">
            <h2 id="rr-h">Records ({r.records.length})</h2>
            <ul className="mono">{r.records.map((x) => <li key={x.record_id}><a href={`#/records/${x.record_id}`}>{x.record_id}</a> v{x.version}</li>)}</ul>
          </section>
          {r.manifest ? (
            <details className="card section">
              <summary>Manifest</summary>
              <pre className="report-text">{JSON.stringify(r.manifest, null, 2)}</pre>
            </details>
          ) : null}
        </>
      ) : null}
    </>
  );
}
