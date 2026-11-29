import { useState, type FormEvent } from "react";
import { listLicensees } from "../../api/governance";
import { ApiError } from "../../api/http";
import {
  COHORT_KEYS, createRelease, EXPORT_TYPES, type ExportType, type GateCounts, type GateResult, type NewRelease,
} from "../../api/releases";
import { navigate } from "../../app/router";
import "../../components/admin/admin.css";
import { ErrorNotice, Notice } from "../../components/common/Notice";
import { GateChecklist } from "../../components/releases/GateChecklist";
import { useApi } from "../../hooks/useApi";

const TYPE_LABEL: Record<ExportType, string> = {
  release: "Release to a licensee", reid_sample: "Re-identification test sample", catalogue: "Catalogue (counts only)",
};
const NUMERIC = new Set(["year_from", "year_to"]);

// New release (SPEC §13.3-§13.7): choose the export type and licensee, then either a cohort filter or a list of
// Record IDs. The station runs the gate G1-G11; if any check fails nothing is packaged and the checklist shows why.
export function NewReleasePage() {
  const lic = useApi(listLicensees);
  const [type, setType] = useState<ExportType>("release");
  const [licensee, setLicensee] = useState("");
  const [by, setBy] = useState<"filter" | "ids">("filter");
  const [filter, setFilter] = useState<Record<string, string>>({});
  const [ids, setIds] = useState("");
  const [modality, setModality] = useState("");
  const [size, setSize] = useState("50");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [gate, setGate] = useState<{ gate: GateResult[]; counts?: GateCounts } | null>(null);

  function body(): NewRelease {
    const b: NewRelease = { export_type: type, licensee_id: licensee };
    if (type === "reid_sample") return { ...b, modality: modality.toUpperCase(), sample_size: Number(size) };
    if (by === "ids") return { ...b, record_ids: ids.split(/[\s,]+/).filter(Boolean) };
    const f = Object.fromEntries(Object.entries(filter).filter(([, v]) => v.trim())
      .map(([k, v]) => [k, NUMERIC.has(k) ? Number(v) : v.trim()]));
    return { ...b, filter: f };
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setGate(null);
    try {
      const r = await createRelease(body());
      navigate(`/releases/${r.release_id}`);
    } catch (err) {
      if (err instanceof ApiError && err.code === "gate_failed") {
        setGate({ gate: err.body.gate as GateResult[], counts: err.body.counts as GateCounts | undefined });
      }
      setError(err instanceof Error ? err : new Error(String(err)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page-head"><h1>New release</h1></div>
      <form className="card section" onSubmit={submit} aria-labelledby="nr-h">
        <h2 id="nr-h">What to release</h2>
        <div className="form-grid">
          <div className="field">
            <label htmlFor="nr-type">Export type</label>
            <select id="nr-type" value={type} onChange={(e) => setType(e.target.value as ExportType)}>
              {EXPORT_TYPES.map((t) => <option key={t} value={t}>{TYPE_LABEL[t]}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="nr-lic">Licensee</label>
            <select id="nr-lic" value={licensee} onChange={(e) => setLicensee(e.target.value)}>
              <option value="">Choose…</option>
              {(lic.data?.items ?? []).map((l) => <option key={l.id} value={l.id}>{l.id} · {l.legal_name} ({l.type}, {l.channel})</option>)}
            </select>
          </div>
        </div>
        <ErrorNotice error={lic.error} />
        {type === "reid_sample" ? (
          <div className="form-grid">
            <div className="field"><label htmlFor="nr-mod">Modality (e.g. CT)</label><input id="nr-mod" maxLength={2} value={modality} onChange={(e) => setModality(e.target.value)} /></div>
            <div className="field"><label htmlFor="nr-size">Sample size (50–100)</label><input id="nr-size" type="number" min={50} max={100} value={size} onChange={(e) => setSize(e.target.value)} /></div>
          </div>
        ) : (
          <CohortChooser by={by} setBy={setBy} filter={filter} setFilter={setFilter} ids={ids} setIds={setIds} />
        )}
        <button type="submit" className="btn" disabled={busy || !licensee}>{busy ? "Running the gate…" : "Run gate and package"}</button>
      </form>
      {gate ? <Notice tone="bad">The gate stopped this release. Nothing was packaged.</Notice> : <ErrorNotice error={error} />}
      {gate ? <GateChecklist gate={gate.gate} counts={gate.counts} /> : null}
    </>
  );
}

interface ChooserProps {
  by: "filter" | "ids";
  setBy: (b: "filter" | "ids") => void;
  filter: Record<string, string>;
  setFilter: (f: (o: Record<string, string>) => Record<string, string>) => void;
  ids: string;
  setIds: (s: string) => void;
}

function CohortChooser({ by, setBy, filter, setFilter, ids, setIds }: ChooserProps) {
  return (
    <fieldset className="role-set">
      <legend>Cohort</legend>
      <label className="check"><input type="radio" name="by" checked={by === "filter"} onChange={() => setBy("filter")} /> By filter</label>
      <label className="check"><input type="radio" name="by" checked={by === "ids"} onChange={() => setBy("ids")} /> By Record IDs</label>
      {by === "filter" ? (
        <div className="form-grid">
          {COHORT_KEYS.map((k) => (
            <div className="field" key={k}>
              <label htmlFor={`nr-${k}`}>{k.replace("_", " ")}</label>
              <input id={`nr-${k}`} type={NUMERIC.has(k) ? "number" : "text"} value={filter[k] ?? ""}
                onChange={(e) => setFilter((o) => ({ ...o, [k]: e.target.value }))} />
            </div>
          ))}
        </div>
      ) : (
        <div className="field">
          <label htmlFor="nr-ids">Record IDs (one per line or comma separated)</label>
          <textarea id="nr-ids" rows={4} className="mono" value={ids} onChange={(e) => setIds(e.target.value)} />
        </div>
      )}
    </fieldset>
  );
}
