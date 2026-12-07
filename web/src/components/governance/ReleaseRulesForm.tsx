import { useState } from "react";
import { getReleaseConfig, putReleaseConfig, type ReleaseConfig } from "../../api/governance";
import { useApi } from "../../hooks/useApi";
import { useAction, type Action } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";
import { ErrorNotice } from "../common/Notice";

// Release rules (SPEC §13.2): k for small-group suppression (5 or more). The opt-out list is kept by the
// centre outside the app (CR-02), so there is no list freshness setting. The review mode is shown; only
// "every record" exists (D-042).
export function ReleaseRulesForm() {
  const cfg = useApi(getReleaseConfig);
  const act = useAction();
  if (cfg.error) return <ErrorNotice error={cfg.error} />;
  if (!cfg.data) return null;
  return <Rules key={JSON.stringify(cfg.data)} c={cfg.data} reload={cfg.reload} act={act} />;
}

function Rules({ c, reload, act }: { c: ReleaseConfig; reload: () => void; act: Action }) {
  const [k, setK] = useState(String(c.k_min));
  const ok = Number(k) >= 5;
  const save = () => act.run(() => putReleaseConfig(Number(k)), () => "Release rules saved.").then((r) => r && reload());
  return (
    <section className="card section" aria-labelledby="rr-h">
      <h2 id="rr-h">Release rules</h2>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="rr-k">Smallest group size k</label>
          <input id="rr-k" type="number" min={5} value={k} onChange={(e) => setK(e.target.value)} aria-describedby="rr-k-hint" />
          <span id="rr-k-hint" className="hint">At least 5. Groups with fewer patients are withheld.</span>
        </div>
      </div>
      <p>Review mode: <strong>every record</strong> is reviewed before it is appended.</p>
      <ActionNotice action={act} />
      <button type="button" className="btn" disabled={act.busy || !ok} onClick={save}>Save release rules</button>
    </section>
  );
}
