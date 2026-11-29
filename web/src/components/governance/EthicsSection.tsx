import { useState, type FormEvent } from "react";
import { getEthics, recordApproval, type Approval, type ApprovalInput } from "../../api/governance";
import { useApi } from "../../hooks/useApi";
import { useAction } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";
import { ErrorNotice, Notice } from "../common/Notice";
import { ReleaseRulesForm } from "./ReleaseRulesForm";

type Key = keyof Omit<ApprovalInput, "password" | "legal_opinion" | "ec_amendment_refs" | "cap_unit">;
const FIELDS: { key: Key; label: string; type: "text" | "date" | "number" }[] = [
  { key: "committee_name", label: "Ethics committee", type: "text" },
  { key: "approval_ref", label: "Approval reference", type: "text" },
  { key: "protocol_version", label: "Protocol version", type: "text" },
  { key: "approval_date", label: "Approval date", type: "date" },
  { key: "expiry_date", label: "Expiry date", type: "date" },
  { key: "archive_start", label: "Archive start (oldest study)", type: "date" },
  { key: "waiver_cutoff", label: "Waiver cut-off (newest study)", type: "date" },
  { key: "cohort_cap", label: "Cohort cap", type: "number" },
  { key: "notice_start", label: "Public notice start", type: "date" },
  { key: "optout_window_days", label: "Opt-out window (60–90 days)", type: "number" },
  { key: "legal_opinion_date", label: "Legal opinion date", type: "date" },
];

// Ethics configuration (SPEC §4): the active approval, cohort usage against the cap, history, a new approval
// (password typed again, CR-01) and the release rules (k, opt-out list freshness).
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
      <ApprovalForm onSaved={view.reload} />
      <ReleaseRulesForm />
    </>
  );
}

function ActiveApproval({ a, usage }: { a: Approval; usage: { studies: number; images: number } }) {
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

const EMPTY: Record<string, string> = Object.fromEntries(FIELDS.map((f) => [f.key, ""]));

function ApprovalForm({ onSaved }: { onSaved: () => void }) {
  const [f, setF] = useState<Record<string, string>>({ ...EMPTY, optout_window_days: "60" });
  const [capUnit, setCapUnit] = useState<"images" | "studies">("studies");
  const [legal, setLegal] = useState(false);
  const [refs, setRefs] = useState("");
  const [password, setPassword] = useState("");
  const act = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = {
      ...f, cohort_cap: Number(f.cohort_cap), optout_window_days: Number(f.optout_window_days), cap_unit: capUnit,
      legal_opinion: legal, legal_opinion_date: f.legal_opinion_date || null, password,
      ec_amendment_refs: refs.split(",").map((r) => r.trim()).filter(Boolean),
    } as ApprovalInput;
    const r = await act.run(() => recordApproval(body), (x) => `Approval recorded (#${x.approval_id}).${x.preapproval ? "" : " Pre-approval mode is off."}`);
    setPassword("");
    if (r) onSaved();
  }
  return (
    <form className="card section" onSubmit={submit} aria-labelledby="newap-h">
      <h2 id="newap-h">Record an ethics approval</h2>
      <div className="form-grid">
        {FIELDS.map((x) => (
          <div className="field" key={x.key}>
            <label htmlFor={`ap-${x.key}`}>{x.label}</label>
            <input id={`ap-${x.key}`} type={x.type} value={f[x.key]} onChange={(e) => setF((o) => ({ ...o, [x.key]: e.target.value }))} />
          </div>
        ))}
        <div className="field">
          <label htmlFor="ap-unit">Cap counts</label>
          <select id="ap-unit" value={capUnit} onChange={(e) => setCapUnit(e.target.value as "images" | "studies")}>
            <option value="studies">studies</option>
            <option value="images">images</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="ap-refs">EC amendment references (comma separated)</label>
          <input id="ap-refs" value={refs} onChange={(e) => setRefs(e.target.value)} />
        </div>
      </div>
      <label className="check"><input type="checkbox" checked={legal} onChange={(e) => setLegal(e.target.checked)} /> Legal opinion recorded</label>
      <div className="field">
        <label htmlFor="ap-pw">Your password (typed again to confirm)</label>
        <input id="ap-pw" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      </div>
      <ActionNotice action={act} />
      <button type="submit" className="btn" disabled={act.busy || !password}>Record approval</button>
    </form>
  );
}
