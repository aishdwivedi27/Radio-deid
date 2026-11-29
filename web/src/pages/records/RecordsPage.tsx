import {
  downloadUrl, FILTER_KEYS, getRecordFacets, listRecords, type DownloadFormat, type DownloadKind, type Filters,
} from "../../api/records";
import { buildUrl } from "../../api/http";
import { navigate, useLocation } from "../../app/router";
import { ErrorNotice } from "../../components/common/Notice";
import { RecordFilters } from "../../components/records/RecordFilters";
import { RecordsTable } from "../../components/records/RecordsTable";
import "../../components/records/records.css";
import { useApi } from "../../hooks/useApi";

const DOWNLOADS: { kind: DownloadKind; label: string }[] = [
  { kind: "records", label: "Records" },
  { kind: "images", label: "Images" },
  { kind: "withdrawals", label: "Withdrawals" },
];
const FORMATS: DownloadFormat[] = ["csv", "jsonl", "json"];

export function filtersFrom(query: URLSearchParams): Filters {
  const f: Filters = {};
  for (const k of FILTER_KEYS) {
    const v = query.get(k);
    if (v) f[k] = v;
  }
  return f;
}

// Finalised records with the SPEC §5.4 columns, filters, search, pages of 50 and the append-only downloads.
// Filters live in the URL, so Back and a copied link keep them.
export function RecordsPage() {
  const { query } = useLocation();
  const filters = filtersFrom(query);
  const key = new URLSearchParams(filters as Record<string, string>).toString();
  const page = useApi(() => listRecords(filters), [key]);
  const facets = useApi(getRecordFacets);
  const go = (f: Filters) => navigate(buildUrl("/records", f));
  const categories = Object.fromEntries((facets.data?.finding_categories ?? []).map((c) => [c.code, c.label]));
  const reviewers = Object.fromEntries((facets.data?.reviewers ?? []).map((r) => [r.user_id, r.username]));
  const data = page.data;
  return (
    <>
      <div className="page-head">
        <h1>Records</h1>
        {data ? <span className="hint">{data.total} finalised record{data.total === 1 ? "" : "s"}</span> : null}
      </div>
      <RecordFilters key={key} value={filters} facets={facets.data} onApply={go} />
      <ErrorNotice error={page.error} />
      {data && !data.items.length ? <p className="hint">No finalised records match.</p> : null}
      {data?.items.length ? <RecordsTable items={data.items} categories={categories} reviewers={reviewers} /> : null}
      {data && data.pages > 1 ? <Pager page={data.page} pages={data.pages} onPage={(p) => go({ ...filters, page: String(p) })} /> : null}
      <Downloads />
    </>
  );
}

function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (p: number) => void }) {
  return (
    <nav className="pager" aria-label="Pages">
      <button type="button" className="btn btn-secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Previous
      </button>
      <span aria-current="page">Page {page} of {pages}</span>
      <button type="button" className="btn btn-secondary" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Next
      </button>
    </nav>
  );
}

function Downloads() {
  return (
    <section className="card section" aria-labelledby="dl-h">
      <h2 id="dl-h">Downloads</h2>
      <p className="hint">The append-only files exactly as written, up to the last completed append. Filters do not apply.</p>
      <table className="downloads">
        <tbody>
          {DOWNLOADS.map((d) => (
            <tr key={d.kind}>
              <th scope="row">{d.label}</th>
              {FORMATS.map((fmt) => (
                <td key={fmt}>
                  <a className="btn btn-secondary" href={downloadUrl(d.kind, fmt)} download>
                    {fmt.toUpperCase()}<span className="visually-hidden"> {d.label.toLowerCase()}</span>
                  </a>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
