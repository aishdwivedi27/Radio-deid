import { useState, type FormEvent } from "react";
import { listReidTests, recordReidTest, type ReidInput } from "../../api/governance";
import { useApi } from "../../hooks/useApi";
import { useAction } from "../../hooks/useAction";
import { ActionNotice, FREE_TEXT_WARNING } from "../common/ActionNotice";
import { ErrorNotice } from "../common/Notice";

const EMPTY = { modality: "", tester: "", tested_on: "", method: "", cases_attempted: "", cases_reidentified: "0", notes: "", release_id: "" };

// Re-identification tests (SPEC §13.7, G6): pass means nobody was re-identified; the latest test per modality
// counts. Tester names and methods stay on this Custodian screen.
export function ReidSection() {
  const tests = useApi(listReidTests);
  const status = Object.entries(tests.data?.by_modality ?? {});
  return (
    <>
      <ReidForm onDone={tests.reload} />
      <ErrorNotice error={tests.error} />
      {tests.data ? (
        <section className="card section" aria-labelledby="rt-h">
          <h2 id="rt-h">Latest result per modality</h2>
          {status.length ? (
            <ul>{status.map(([m, s]) => <li key={m}><strong>{m}</strong>: <span className={`chip chip-${s.result === "pass" ? "ok" : "bad"}`}>{s.result}</span> on {s.tested_on}</li>)}</ul>
          ) : <p className="hint">No tests recorded: releases to licensees and annotators fail G6.</p>}
          {tests.data.items.length ? (
            <div className="table-wrap">
              <table>
                <caption className="visually-hidden">All re-identification tests</caption>
                <thead><tr><th scope="col">#</th><th scope="col">Modality</th><th scope="col">Tested</th><th scope="col">Tester</th><th scope="col" className="num">Attempted</th><th scope="col" className="num">Re-identified</th><th scope="col">Result</th></tr></thead>
                <tbody>
                  {tests.data.items.map((t) => (
                    <tr key={t.id}><td>{t.id}</td><td>{t.modality}</td><td>{t.tested_on}</td><td>{t.tester}</td>
                      <td className="num">{t.cases_attempted}</td><td className="num">{t.cases_reidentified}</td><td>{t.result}</td></tr>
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

function ReidForm({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState(EMPTY);
  const act = useAction();
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setF((o) => ({ ...o, [k]: e.target.value }));
  async function submit(e: FormEvent) {
    e.preventDefault();
    const body: ReidInput = { ...f, modality: f.modality.toUpperCase(), cases_attempted: Number(f.cases_attempted),
      cases_reidentified: Number(f.cases_reidentified), release_id: f.release_id.trim() || null };
    const r = await act.run(() => recordReidTest(body), (x) => `Test #${x.id} recorded: ${x.result}.`);
    if (r) { setF(EMPTY); onDone(); }
  }
  return (
    <form className="card section" onSubmit={submit} aria-labelledby="rf-h">
      <h2 id="rf-h">Record a re-identification test</h2>
      <div className="form-grid">
        <div className="field"><label htmlFor="rf-m">Modality (e.g. CT)</label><input id="rf-m" maxLength={2} value={f.modality} onChange={set("modality")} /></div>
        <div className="field"><label htmlFor="rf-d">Tested on</label><input id="rf-d" type="date" value={f.tested_on} onChange={set("tested_on")} /></div>
        <div className="field"><label htmlFor="rf-t">Tester</label><input id="rf-t" value={f.tester} onChange={set("tester")} /></div>
        <div className="field"><label htmlFor="rf-a">Cases attempted</label><input id="rf-a" type="number" min={1} value={f.cases_attempted} onChange={set("cases_attempted")} /></div>
        <div className="field"><label htmlFor="rf-r">Cases re-identified</label><input id="rf-r" type="number" min={0} value={f.cases_reidentified} onChange={set("cases_reidentified")} /></div>
        <div className="field"><label htmlFor="rf-rel">Sample release ID (optional)</label><input id="rf-rel" value={f.release_id} onChange={set("release_id")} /></div>
      </div>
      <div className="field"><label htmlFor="rf-meth">Method</label><textarea id="rf-meth" rows={2} value={f.method} onChange={set("method")} aria-describedby="rf-warn" /></div>
      <div className="field"><label htmlFor="rf-n">Notes</label><textarea id="rf-n" rows={2} value={f.notes} onChange={set("notes")} aria-describedby="rf-warn" />
        <span id="rf-warn" className="hint">{FREE_TEXT_WARNING}</span></div>
      <ActionNotice action={act} />
      <button type="submit" className="btn" disabled={act.busy || !f.modality || !f.tested_on || !f.tester.trim() || !f.method.trim() || !f.cases_attempted}>Record test</button>
    </form>
  );
}
