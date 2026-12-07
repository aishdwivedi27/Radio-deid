import { useState, type FormEvent } from "react";
import { getEthics, recordApproval, type Approval } from "../../api/governance";
import { useApi } from "../../hooks/useApi";
import { useAction } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";
import { ErrorNotice, Notice } from "../common/Notice";
import { ReleaseRulesForm } from "./ReleaseRulesForm";

// Ethics approval (SPEC §4, CR-02 / D-065): the letter stays with the centre as a hard copy. The Custodian
// ticks the declaration, enters the reference number and approval date, and types their password again
// (CR-01). Expiry, legal opinion, opt-out and the cohort limits are the centre's responsibility on paper.
export function EthicsSection() {
  const view = useApi(getEthics);
  const v = view.data;
  return (
    <>
      <ErrorNotice error={view.error} />
      {v ? (
        <section className="card section" aria-labelledby="eth-h">
          <h2 id="eth-h">Ethics approval</h2>
          {v.active ? <ActiveApproval a={v.active} usage={v.usage} />
            : <Notice tone="warn">No approval recorded: the station is in pre-approval mode and accepts synthetic files only.</Notice>}
          {v.history.length > 1 ? (
            <p className="hint">Earlier approvals: {v.history.filter((h) => !h.active).map((h) => `${h.approval_ref} (${h.approval_date})`).join(", ")}</p>
          ) : null}
        </section>
      ) : null}
      {v ? <ApprovalForm declaration={v.attestation} onSaved={view.reload} /> : null}
      <ReleaseRulesForm />
    </>
  );
}

function ActiveApproval({ a, usage }: { a: Approval; usage: { studies: number; images: number } }) {
  if (a.attested) {
    return (
      <dl className="form-grid">
        <div><dt>Reference</dt><dd>{a.approval_ref}</dd></div>
        <div><dt>Approval date</dt><dd>{a.approval_date}</dd></div>
        <div><dt>Recorded</dt><dd>attested by {a.created_by} on {a.created_at.slice(0, 10)}; letter held on file at the centre</dd></div>
        <div><dt>Records so far</dt><dd>{usage.studies} studies, {usage.images} images</dd></div>
      </dl>
    );
  }
  // An approval recorded before CR-02 keeps the details it stored, and the app still applies them.
  const used = a.cap_unit === "studies" ? usage.studies : usage.images;
  return (
    <dl className="form-grid">
      <div><dt>Reference</dt><dd>{a.approval_ref} · protocol {a.protocol_version}</dd></div>
      <div><dt>Committee</dt><dd>{a.committee_name}</dd></div>
      <div><dt>Valid</dt><dd>{a.approval_date} to {a.expiry_date}</dd></div>
      <div><dt>Studies dated</dt><dd>{a.archive_start} to {a.waiver_cutoff}</dd></div>
      <div><dt>Cohort used</dt><dd>{used} of {a.cohort_cap} {a.cap_unit}</dd></div>
      <div><dt>Opt-out window</dt><dd>{a.optout_window_days} days from {a.notice_start}</dd></div>
      <div><dt>Legal opinion</dt><dd>{a.legal_opinion ? `recorded ${a.legal_opinion_date ?? ""}` : "not recorded"}</dd></div>
      <div><dt>EC amendments</dt><dd>{a.ec_amendment_refs.join(", ") || "none"}</dd></div>
    </dl>
  );
}

function ApprovalForm({ declaration, onSaved }: { declaration: string; onSaved: () => void }) {
  const [attested, setAttested] = useState(false);
  const [ref, setRef] = useState("");
  const [date, setDate] = useState("");
  const [password, setPassword] = useState("");
  const act = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = { attested, approval_ref: ref.trim(), approval_date: date, password };
    const r = await act.run(() => recordApproval(body), (x) => `Approval recorded (#${x.approval_id}).${x.preapproval ? "" : " Pre-approval mode is off."}`);
    setPassword("");
    if (r) {
      setAttested(false);
      setRef("");
      setDate("");
      onSaved();
    }
  }
  const ready = attested && ref.trim() !== "" && date !== "" && password !== "";
  return (
    <form className="card section" onSubmit={submit} aria-labelledby="newap-h">
      <h2 id="newap-h">Record an ethics approval</h2>
      <p className="hint">Keep the approval letter on file at the centre. Only the reference number and the approval date are stored here.</p>
      <label className="check">
        <input type="checkbox" checked={attested} onChange={(e) => setAttested(e.target.checked)} /> {declaration}
      </label>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="ap-ref">Approval reference number</label>
          <input id="ap-ref" maxLength={80} value={ref} onChange={(e) => setRef(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="ap-date">Approval date</label>
          <input id="ap-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </div>
      </div>
      <div className="field">
        <label htmlFor="ap-pw">Your password (typed again to sign)</label>
        <input id="ap-pw" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      </div>
      <ActionNotice action={act} />
      <button type="submit" className="btn" disabled={act.busy || !ready}>Sign and record approval</button>
    </form>
  );
}
