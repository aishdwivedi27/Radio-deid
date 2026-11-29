import { useState, type FormEvent } from "react";
import type { Filters, RecordFacets } from "../../api/records";

interface Props {
  value: Filters;
  facets: RecordFacets | null;
  onApply: (f: Filters) => void;
}

// Search (prefix of a Record ID or Patient code) and the SPEC §5.4 filters, plus "show withdrawn".
export function RecordFilters({ value, facets, onApply }: Props) {
  const [draft, setDraft] = useState<Filters>(value);
  const set = (k: keyof Filters, v: string) => setDraft((d) => ({ ...d, [k]: v }));
  function submit(e: FormEvent) {
    e.preventDefault();
    onApply({ ...draft, q: draft.q?.trim().toUpperCase(), page: undefined });
  }
  function clear() {
    setDraft({});
    onApply({});
  }
  const select = (k: keyof Filters, label: string, options: { value: string; label: string }[]) => (
    <div className="field">
      <label htmlFor={`f-${k}`}>{label}</label>
      <select id={`f-${k}`} value={draft[k] ?? ""} onChange={(e) => set(k, e.target.value)}>
        <option value="">Any</option>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </div>
  );
  const plain = (xs: string[] = []) => xs.map((x) => ({ value: x, label: x }));
  return (
    <form className="card section filters" onSubmit={submit} role="search" aria-label="Filter records">
      <div className="field">
        <label htmlFor="f-q">Record ID or Patient code</label>
        <input id="f-q" value={draft.q ?? ""} maxLength={13} spellCheck={false} placeholder="S… or P…"
          onChange={(e) => set("q", e.target.value)} />
      </div>
      {select("modality", "Modality", plain(facets?.modalities))}
      {select("body_part", "Body part", plain(facets?.body_parts))}
      <div className="field">
        <label htmlFor="f-from">Study date from</label>
        <input id="f-from" type="date" value={draft.from ?? ""} onChange={(e) => set("from", e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="f-to">Study date to</label>
        <input id="f-to" type="date" value={draft.to ?? ""} onChange={(e) => set("to", e.target.value)} />
      </div>
      {select("reviewer", "Reviewer", (facets?.reviewers ?? []).map((r) => ({ value: r.user_id, label: r.username })))}
      {select("has_report", "Report", [{ value: "true", label: "With report" }, { value: "false", label: "No report" }])}
      {select("finding_category", "Finding category",
        (facets?.finding_categories ?? []).map((c) => ({ value: c.code, label: c.label })))}
      <label className="check">
        <input type="checkbox" checked={draft.withdrawn === "true"}
          onChange={(e) => set("withdrawn", e.target.checked ? "true" : "")} />
        Show withdrawn records
      </label>
      <div className="filter-actions">
        <button type="submit" className="btn">Apply</button>
        <button type="button" className="btn btn-secondary" onClick={clear}>Clear</button>
      </div>
    </form>
  );
}
