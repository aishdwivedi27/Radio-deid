import { listReleases, releaseZipUrl } from "../../api/releases";
import "../../components/admin/admin.css";
import { formatWhen } from "../../components/common/format";
import { ErrorNotice } from "../../components/common/Notice";
import { useApi } from "../../hooks/useApi";

const TONE = { complete: "ok", packaging: "warn", failed: "bad" } as const;

// Releases (SPEC §13): every release, re-identification sample and catalogue, newest first. Admin and Reviewer.
export function ReleasesPage() {
  const list = useApi(listReleases);
  return (
    <>
      <div className="page-head">
        <h1>Releases</h1>
        <span className="actions"><a className="btn" href="#/releases/new">New release</a></span>
      </div>
      <ErrorNotice error={list.error} />
      {list.data && !list.data.length ? <p className="hint">No releases yet.</p> : null}
      {list.data?.length ? (
        <div className="table-wrap card">
          <table>
            <caption className="visually-hidden">Releases</caption>
            <thead>
              <tr>
                <th scope="col">Release</th><th scope="col">Type</th><th scope="col">Licensee</th><th scope="col">State</th>
                <th scope="col" className="num">Records</th><th scope="col" className="num">Images</th><th scope="col">Created</th><th scope="col">Package</th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((r) => (
                <tr key={r.release_id}>
                  <td><a className="mono" href={`#/releases/${r.release_id}`}>{r.release_id}</a></td>
                  <td>{r.export_type.replace("_", " ")}</td>
                  <td className="mono">{r.licensee_id}</td>
                  <td><span className={`chip chip-${TONE[r.state]}`}>{r.state}</span></td>
                  <td className="num">{r.record_count ?? "—"}</td>
                  <td className="num">{r.image_count ?? "—"}</td>
                  <td>{formatWhen(r.created_at)}</td>
                  <td>{r.state === "complete" ? <a href={releaseZipUrl(r.release_id)} download aria-label={`Download ${r.release_id}`}>Download</a> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}
