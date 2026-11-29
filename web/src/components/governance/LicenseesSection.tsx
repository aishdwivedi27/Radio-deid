import { useState, type FormEvent } from "react";
import {
  CHANNELS, createLicensee, LICENSEE_TYPES, listLicensees, updateLicensee, type Licensee, type LicenseeInput,
} from "../../api/governance";
import { useApi } from "../../hooks/useApi";
import { useAction } from "../../hooks/useAction";
import { ActionNotice, FREE_TEXT_WARNING } from "../common/ActionNotice";
import { ErrorNotice } from "../common/Notice";

const DATES: { key: keyof LicenseeInput; label: string }[] = [
  { key: "dac_approval_date", label: "DAC approval date" },
  { key: "ec_notified_date", label: "EC notified date" },
  { key: "licence_start", label: "Licence start" },
  { key: "licence_expiry", label: "Licence expiry" },
  { key: "confidentiality_date", label: "Confidentiality agreement" },
  { key: "deletion_certificate_date", label: "Deletion certificate" },
];
const TONE = { active: "ok", expiring: "warn", expired: "bad", no_licence: "neutral" } as const;
const EMPTY: LicenseeInput = {
  legal_name: "", type: "licensee", channel: "direct", purpose: "", dac_approval_ref: null, dac_approval_date: null,
  ec_notified_date: null, licence_ref: null, licence_start: null, licence_expiry: null, confidentiality_date: null,
  deletion_certificate_date: null,
};

// Licensee register (SPEC §13.6): who may receive data, on which channel, with the DAC approval, EC
// notification, licence dates and deletion certificate. Changes are audited with field names only.
export function LicenseesSection() {
  const list = useApi(listLicensees);
  const [editing, setEditing] = useState<Licensee | null>(null);
  return (
    <>
      <LicenseeForm key={editing?.id ?? "new"} editing={editing} onDone={() => { setEditing(null); list.reload(); }} />
      <ErrorNotice error={list.error} />
      {list.data?.items.length ? (
        <div className="table-wrap card">
          <table>
            <caption className="visually-hidden">Licensees</caption>
            <thead><tr><th scope="col">ID</th><th scope="col">Name</th><th scope="col">Type / channel</th><th scope="col">DAC ref</th><th scope="col">Licence</th><th scope="col"><span className="visually-hidden">Edit</span></th></tr></thead>
            <tbody>
              {list.data.items.map((l) => (
                <tr key={l.id}>
                  <td className="mono">{l.id}</td><td>{l.legal_name}</td><td>{l.type} / {l.channel}</td><td>{l.dac_approval_ref ?? "—"}</td>
                  <td><span className={`chip chip-${TONE[l.licence_status]}`}>{l.licence_status.replace("_", " ")}</span>
                    {l.days_to_expiry !== null ? <span className="hint"> {l.days_to_expiry} days</span> : null}</td>
                  <td><button type="button" className="btn btn-secondary" aria-label={`Edit ${l.id}`} onClick={() => setEditing(l)}>Edit</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : list.data ? <p className="hint">No licensees yet.</p> : null}
    </>
  );
}

function LicenseeForm({ editing, onDone }: { editing: Licensee | null; onDone: () => void }) {
  const [id, setId] = useState(editing?.id ?? "");
  const [f, setF] = useState<LicenseeInput>(editing ? { ...EMPTY, ...pick(editing) } : EMPTY);
  const act = useAction();
  const set = (k: keyof LicenseeInput, v: string) => setF((o) => ({ ...o, [k]: v === "" && k !== "legal_name" && k !== "purpose" ? null : v }));
  async function submit(e: FormEvent) {
    e.preventDefault();
    const r = await act.run(() => (editing ? updateLicensee(editing.id, f) : createLicensee(id.trim().toUpperCase(), f)),
      (x) => `Licensee ${x.id} saved.`);
    if (r) onDone();
  }
  return (
    <form className="card section" onSubmit={submit} aria-labelledby="lic-h">
      <h2 id="lic-h">{editing ? `Edit licensee ${editing.id}` : "New licensee"}</h2>
      <div className="form-grid">
        {!editing ? (
          <div className="field"><label htmlFor="lic-id">ID (A–Z, 0–9, -)</label><input id="lic-id" value={id} onChange={(e) => setId(e.target.value)} /></div>
        ) : null}
        <div className="field"><label htmlFor="lic-name">Legal name</label><input id="lic-name" value={f.legal_name} onChange={(e) => set("legal_name", e.target.value)} /></div>
        <div className="field"><label htmlFor="lic-type">Type</label>
          <select id="lic-type" value={f.type} onChange={(e) => set("type", e.target.value)}>{LICENSEE_TYPES.map((t) => <option key={t}>{t}</option>)}</select></div>
        <div className="field"><label htmlFor="lic-ch">Channel</label>
          <select id="lic-ch" value={f.channel} onChange={(e) => set("channel", e.target.value)}>{CHANNELS.map((c) => <option key={c}>{c}</option>)}</select></div>
        <div className="field"><label htmlFor="lic-dac">DAC approval ref</label><input id="lic-dac" value={f.dac_approval_ref ?? ""} onChange={(e) => set("dac_approval_ref", e.target.value)} /></div>
        <div className="field"><label htmlFor="lic-ref">Licence ref</label><input id="lic-ref" value={f.licence_ref ?? ""} onChange={(e) => set("licence_ref", e.target.value)} /></div>
        {DATES.map((d) => (
          <div className="field" key={d.key}><label htmlFor={`lic-${d.key}`}>{d.label}</label>
            <input id={`lic-${d.key}`} type="date" value={(f[d.key] as string | null) ?? ""} onChange={(e) => set(d.key, e.target.value)} /></div>
        ))}
      </div>
      <div className="field"><label htmlFor="lic-purpose">Purpose</label>
        <textarea id="lic-purpose" rows={2} maxLength={2000} value={f.purpose} aria-describedby="lic-warn" onChange={(e) => set("purpose", e.target.value)} />
        <span id="lic-warn" className="hint">{FREE_TEXT_WARNING}</span></div>
      <ActionNotice action={act} />
      <button type="submit" className="btn" disabled={act.busy || !f.legal_name.trim() || (!editing && !id.trim())}>Save licensee</button>
      {editing ? <button type="button" className="btn btn-secondary" onClick={onDone}>Cancel</button> : null}
    </form>
  );
}

function pick(l: Licensee): LicenseeInput {
  return Object.fromEntries(Object.keys(EMPTY).map((k) => [k, l[k as keyof LicenseeInput]])) as unknown as LicenseeInput;
}
