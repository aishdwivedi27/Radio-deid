import { useRef, useState, type FormEvent } from "react";
import { getLists, importList, LIST_TYPES } from "../../api/governance";
import { useApi } from "../../hooks/useApi";
import { useAction } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";
import { formatWhen } from "../common/format";
import { ErrorNotice } from "../common/Notice";

const LABEL: Record<string, string> = {
  OPT_OUT: "Opt-out", STAFF_VIP: "Staff / VIP", MEDICO_LEGAL: "Medico-legal", CONSENT: "Consent",
};

// Patient lists (SPEC §4.3): a CSV with a `uhid` column (CONSENT also `consent` Yes/No and an optional
// `consent_date`). The station turns each UHID into a patient code at once and keeps no raw ID; the screen
// never reads or shows the file. Matching finalised records are withdrawn. Counts only. The opt-out list
// is kept by the centre outside the app (CR-02); OPT_OUT versions imported earlier still show in the table.
export function ListsSection() {
  const lists = useApi(getLists);
  return (
    <>
      <ImportForm onDone={lists.reload} />
      <ErrorNotice error={lists.error} />
      {lists.data ? (
        <section className="card section" aria-labelledby="lv-h">
          <h2 id="lv-h">Imports</h2>
          <ul>
            {LIST_TYPES.map((t) => (
              <li key={t}>{LABEL[t]}: last imported {lists.data?.last_import[t] ? formatWhen(lists.data.last_import[t]) : "never"}</li>
            ))}
          </ul>
          {lists.data.versions.length ? (
            <div className="table-wrap">
              <table>
                <caption className="visually-hidden">List versions, newest first</caption>
                <thead><tr><th scope="col">Version</th><th scope="col">List</th><th scope="col" className="num">Rows</th><th scope="col" className="num">Matched records</th><th scope="col">Imported</th></tr></thead>
                <tbody>
                  {lists.data.versions.map((v) => (
                    <tr key={v.list_version}>
                      <td className="num">{v.list_version}</td><td>{LABEL[v.list_type] ?? v.list_type}</td>
                      <td className="num">{v.rows}</td><td className="num">{v.matched}</td><td>{formatWhen(v.imported_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>
      ) : null}
    </>
  );
}

function ImportForm({ onDone }: { onDone: () => void }) {
  const [type, setType] = useState<string>(LIST_TYPES[0]);
  const [file, setFile] = useState<File | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const act = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    const r = await act.run(() => importList(type, file),
      (x) => `${LABEL[type]} list imported as version ${x.list_version}; ${x.withdrawn} record${x.withdrawn === 1 ? "" : "s"} withdrawn.`);
    if (r) {
      setFile(null);
      if (input.current) input.current.value = "";
      onDone();
    }
  }
  return (
    <form className="card section" onSubmit={submit} aria-labelledby="li-h">
      <h2 id="li-h">Import a patient list</h2>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="li-type">List</label>
          <select id="li-type" value={type} onChange={(e) => setType(e.target.value)}>
            {LIST_TYPES.map((t) => <option key={t} value={t}>{LABEL[t]}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="li-file">CSV file</label>
          <input id="li-file" ref={input} type="file" accept=".csv,text/csv" aria-describedby="li-hint"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
      </div>
      <p id="li-hint" className="hint">
        UTF-8 CSV with a <code>uhid</code> column{type === "CONSENT" ? ", a consent column (Yes/No) and an optional consent_date (YYYY-MM-DD)" : ""}.
        IDs are converted to patient codes at once and never stored.
      </p>
      <ActionNotice action={act} />
      <button type="submit" className="btn" disabled={act.busy || !file}>Import</button>
    </form>
  );
}
