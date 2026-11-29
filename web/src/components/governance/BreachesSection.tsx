import { useState, type FormEvent } from "react";
import { closeBreach, listBreaches, markEcNotified, openBreach, pauseReleases, type Breach } from "../../api/governance";
import { useSession } from "../../app/session";
import { useApi } from "../../hooks/useApi";
import { useAction } from "../../hooks/useAction";
import { ActionNotice, FREE_TEXT_WARNING } from "../common/ActionNotice";
import { formatWhen } from "../common/format";
import { ErrorNotice, Notice } from "../common/Notice";

const ids = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

// Breach log (SPEC §13.8, TR-BRCH-01..02): open, EC notified within 72 h, close; only the Custodian pauses
// releases while a breach is open (D-046). Admin and Custodian.
export function BreachesSection() {
  const { can } = useSession();
  const list = useApi(listBreaches);
  const act = useAction();
  const run = (call: () => Promise<unknown>, msg: string) => act.run(call, () => msg).then(() => list.reload());
  return (
    <>
      {list.data?.releases_paused ? <Notice tone="bad">Releases are paused while a breach is open.</Notice> : null}
      <OpenForm onDone={list.reload} />
      <ActionNotice action={act} />
      <ErrorNotice error={list.error} />
      {(list.data?.items ?? []).map((b) => (
        <BreachCard key={b.id} b={b} busy={act.busy} canPause={can("ethics.configure")}
          onNotified={() => run(() => markEcNotified(b.id), `Breach BR-${b.id}: EC notified.`)}
          onClose={(notes) => run(() => closeBreach(b.id, notes || null), `Breach BR-${b.id} closed.`)}
          onPause={(p) => run(() => pauseReleases(b.id, p), p ? "Releases paused." : "Releases resumed.")} />
      ))}
      {list.data && !list.data.items.length ? <p className="hint">No breaches recorded.</p> : null}
    </>
  );
}

interface CardProps {
  b: Breach;
  busy: boolean;
  canPause: boolean;
  onNotified: () => void;
  onClose: (notes: string) => void;
  onPause: (paused: boolean) => void;
}

function BreachCard({ b, busy, canPause, onNotified, onClose, onPause }: CardProps) {
  const [notes, setNotes] = useState("");
  const open = b.state === "open";
  return (
    <section className="card section" aria-labelledby={`br-${b.id}`}>
      <div className="panel-head">
        <h2 id={`br-${b.id}`}>BR-{b.id}</h2>
        <span className={`chip chip-${open ? "bad" : "ok"}`}>{b.state}</span>
      </div>
      <p>Discovered {formatWhen(b.discovered_at)}. {b.description}</p>
      <p className="hint">Affected releases: {b.affected.release_ids?.join(", ") || "none"} · licensees: {b.affected.licensee_ids?.join(", ") || "none"}</p>
      {b.ec_notified_at ? <p>EC notified {formatWhen(b.ec_notified_at)}.</p>
        : open && b.hours_left !== null ? <Notice tone={b.overdue ? "bad" : "warn"}>{b.overdue ? `EC notification overdue by ${Math.abs(Math.round(b.hours_left))} h.` : `${Math.round(b.hours_left)} h left to notify the EC.`}</Notice> : null}
      {open ? (
        <div className="row-actions">
          {!b.ec_notified_at ? <button type="button" className="btn btn-secondary" disabled={busy} onClick={onNotified}>EC notified now</button> : null}
          {canPause ? <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => onPause(!b.releases_paused)}>{b.releases_paused ? "Resume releases" : "Pause releases"}</button> : null}
          <div className="field">
            <label htmlFor={`brn-${b.id}`}>Closing statutory notes (optional)</label>
            <input id={`brn-${b.id}`} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>
          <button type="button" className="btn btn-danger" disabled={busy} onClick={() => onClose(notes)}>Close breach</button>
        </div>
      ) : <p className="hint">Closed {formatWhen(b.closed_at)}.</p>}
    </section>
  );
}

function OpenForm({ onDone }: { onDone: () => void }) {
  const [when, setWhen] = useState("");
  const [desc, setDesc] = useState("");
  const [rels, setRels] = useState("");
  const [lics, setLics] = useState("");
  const act = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const r = await act.run(() => openBreach({ discovered_at: new Date(when).toISOString(), description: desc,
      affected_release_ids: ids(rels), affected_licensee_ids: ids(lics), statutory_notes: "" }), (x) => `Breach BR-${x.id} opened.`);
    if (r) { setWhen(""); setDesc(""); setRels(""); setLics(""); onDone(); }
  }
  return (
    <form className="card section" onSubmit={submit} aria-labelledby="bo-h">
      <h2 id="bo-h">Open a breach</h2>
      <div className="form-grid">
        <div className="field"><label htmlFor="bo-w">Discovered at</label><input id="bo-w" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></div>
        <div className="field"><label htmlFor="bo-r">Affected release IDs (comma separated)</label><input id="bo-r" value={rels} onChange={(e) => setRels(e.target.value)} /></div>
        <div className="field"><label htmlFor="bo-l">Affected licensee IDs (comma separated)</label><input id="bo-l" value={lics} onChange={(e) => setLics(e.target.value)} /></div>
      </div>
      <div className="field"><label htmlFor="bo-d">What happened</label>
        <textarea id="bo-d" rows={3} value={desc} aria-describedby="bo-warn" onChange={(e) => setDesc(e.target.value)} />
        <span id="bo-warn" className="hint">{FREE_TEXT_WARNING}</span></div>
      <ActionNotice action={act} />
      <button type="submit" className="btn" disabled={act.busy || !when || !desc.trim()}>Open breach</button>
    </form>
  );
}
