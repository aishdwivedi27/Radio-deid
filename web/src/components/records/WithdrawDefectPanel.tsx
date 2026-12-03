import { useState } from "react";
import { listBreaches } from "../../api/governance";
import { withdrawForDefect } from "../../api/records";
import { useAction } from "../../hooks/useAction";
import { useApi } from "../../hooks/useApi";
import { ActionNotice } from "../common/ActionNotice";
import { Notice } from "../common/Notice";

// Custodian: withdraw a finalised record for a de-identification defect (INCIDENT_RUNBOOK Step 4; D-061).
// Only under an open breach; the breach entry holds the description, so no free text is asked for here.
export function WithdrawDefectPanel({ rid, onDone }: { rid: string; onDone: () => void }) {
  const breaches = useApi(listBreaches);
  const action = useAction();
  const [breach, setBreach] = useState("");
  const [password, setPassword] = useState("");
  const [sure, setSure] = useState(false);
  const open = (breaches.data?.items ?? []).filter((b) => b.state === "open");
  const ready = breach !== "" && password.length > 0 && sure;
  async function submit() {
    const done = await action.run(() => withdrawForDefect(rid, Number(breach), password),
      (r) => `Withdrawn under ${r.breach}. The next release, catalogue and re-identification sample leave it out.`);
    setPassword("");
    if (done) onDone();
  }
  return (
    <section className="card section" aria-labelledby="wd-h">
      <h2 id="wd-h">Withdraw for a de-identification defect</h2>
      <p>Use this only when identifying data was found in this approved record. The record leaves the output folder
        and every later release; the rows already written stay in the append-only files, and a withdrawal row is added.
        This cannot be undone.</p>
      {open.length === 0 ? (
        <Notice tone="warn">Open a breach first (Governance → Breach log). A record is withdrawn for a defect only under an open breach.</Notice>
      ) : (
        <div className="form-grid">
          <div className="field"><label htmlFor="wd-breach">Breach</label>
            <select id="wd-breach" value={breach} onChange={(e) => setBreach(e.target.value)}>
              <option value="">Choose…</option>
              {open.map((b) => <option key={b.id} value={String(b.id)}>BR-{b.id}</option>)}
            </select></div>
          <div className="field"><label htmlFor="wd-pw">Your password</label>
            <input id="wd-pw" type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} /></div>
          <div className="field"><label><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} />
            {" "}I understand this record will be withdrawn for good.</label></div>
        </div>
      )}
      <ActionNotice action={action} />
      <button type="button" className="btn btn-danger" disabled={action.busy || !ready} onClick={submit}>
        Withdraw record
      </button>
    </section>
  );
}
