import { useState } from "react";
import { getSettings, putInputRoots, putProcessing, putRetention, putSod, type TechSettings } from "../../api/admin";
import { useApi } from "../../hooks/useApi";
import { useAction, type Action } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";
import { ErrorNotice } from "../common/Notice";

// Technical settings (SPEC §2): output root (read-only, from settings.toml), allowed input roots, OCR/NER,
// retention and separation of duties; the date mode is shown, locked while an ethics approval is active.
export function SettingsSection() {
  const s = useApi(getSettings);
  const act = useAction();
  if (s.error) return <ErrorNotice error={s.error} />;
  if (!s.data) return <p className="hint">Loading…</p>;
  return <SettingsForms key={JSON.stringify(s.data)} data={s.data} reload={s.reload} act={act} />;
}

// The action lives in the parent: a save reloads the settings, which remounts these forms.
function SettingsForms({ data, reload, act }: { data: TechSettings; reload: () => void; act: Action }) {
  const [roots, setRoots] = useState(data.input_roots.join("\n"));
  const [ocr, setOcr] = useState(data.ocr_enabled);
  const [ner, setNer] = useState(data.ner_enabled);
  const [days, setDays] = useState(String(data.retention_days));
  const save = (call: () => Promise<unknown>, msg: string) => act.run(call, () => msg).then((r) => r && reload());
  const rootList = roots.split("\n").map((r) => r.trim()).filter(Boolean);
  return (
    <>
      <ActionNotice action={act} />
      <section className="card section" aria-labelledby="out-h">
        <h2 id="out-h">Folders</h2>
        <p>Output folder: <span className="mono">{data.output_root}</span> <span className="hint">(set in settings.toml)</span></p>
        <div className="field">
          <label htmlFor="roots">Allowed input folders (one per line)</label>
          <textarea id="roots" rows={4} value={roots} spellCheck={false} onChange={(e) => setRoots(e.target.value)} aria-describedby="roots-hint" />
          <span id="roots-hint" className="hint">Operators may start a folder job only inside these folders. A removable drive may be listed; it shows as not connected when unplugged.</span>
        </div>
        <button type="button" className="btn" disabled={act.busy} onClick={() => save(() => putInputRoots(rootList), "Input folders saved.")}>Save input folders</button>
      </section>
      <section className="card section" aria-labelledby="proc-h">
        <h2 id="proc-h">Processing</h2>
        <label className="check"><input type="checkbox" checked={ocr} onChange={(e) => setOcr(e.target.checked)} /> Mask burned-in text with OCR</label>
        <label className="check"><input type="checkbox" checked={ner} onChange={(e) => setNer(e.target.checked)} /> Find names in reports with NER</label>
        <button type="button" className="btn" disabled={act.busy} onClick={() => save(() => putProcessing(ocr, ner), "Processing settings saved.")}>Save processing</button>
        <p>Date handling: <strong>{data.date_mode}</strong>{data.date_mode_locked ? " (locked while an ethics approval is active)" : ""}</p>
      </section>
      <section className="card section" aria-labelledby="ret-h">
        <h2 id="ret-h">Retention and review</h2>
        <div className="field">
          <label htmlFor="ret">Keep rejected and withdrawn work copies for (days)</label>
          <input id="ret" type="number" min={1} max={3650} value={days} onChange={(e) => setDays(e.target.value)} />
        </div>
        <button type="button" className="btn" disabled={act.busy || !(Number(days) >= 1)} onClick={() => save(() => putRetention(Number(days)), "Retention saved.")}>Save retention</button>
        <p>
          Separation of duties is <strong>{data.sod_enabled ? "on" : "off"}</strong>: {data.sod_enabled
            ? "nobody approves a record from a job they started." : "a reviewer may approve their own job."}
        </p>
        <button type="button" className="btn btn-secondary" disabled={act.busy}
          onClick={() => save(() => putSod(!data.sod_enabled), `Separation of duties turned ${data.sod_enabled ? "off" : "on"}.`)}>
          Turn separation of duties {data.sod_enabled ? "off" : "on"}
        </button>
      </section>
    </>
  );
}
