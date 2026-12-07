import type { FormEvent } from "react";
import type { PendingDetail, ReviewOptions } from "../../api/review";
import { Notice } from "../common/Notice";
import type { Decision, Mode } from "./useDecision";

const NOTE_WARNING = "Do not type names, ID numbers, dates of birth or other identifiers in the note.";
const MODES: { id: Mode; label: string }[] = [
  { id: "approve", label: "Approve (A)" },
  { id: "reject", label: "Reject (R)" },
  { id: "exclude", label: "Exclude (ethics)" },
];

interface Props {
  detail: PendingDetail;
  options: ReviewOptions;
  decision: Decision;
  onSubmit: () => void;
}

// Required checkboxes, optional finding category and note, then Approve; or a reason and note to reject or exclude.
export function ApprovalForm({ detail, options, decision: dec, onSubmit }: Props) {
  const reasons = dec.mode === "reject" ? options.reject_reasons : options.exclude_reasons;
  function submit(e: FormEvent) {
    e.preventDefault();
    onSubmit();
  }
  return (
    <form className="card section decision" onSubmit={submit} aria-labelledby="decision-h">
      <h2 id="decision-h">Decision</h2>
      <div role="radiogroup" aria-label="Decision" className="segmented">
        {MODES.map((m) => (
          <label key={m.id} className={dec.mode === m.id ? "seg on" : "seg"}>
            <input type="radio" name="mode" value={m.id} checked={dec.mode === m.id} onChange={() => dec.setMode(m.id)} />
            {m.label}
          </label>
        ))}
      </div>
      {dec.mode === "approve" ? (
        <>
          {detail.required_checks.map((c) => (
            <label key={c.code} className="check">
              <input type="checkbox" checked={!!dec.ticked[c.code]} onChange={(e) => dec.tick(c.code, e.target.checked)} />
              {c.label}
            </label>
          ))}
          <div className="field">
            <label htmlFor="finding">Finding category (optional)</label>
            <select id="finding" value={dec.category} onChange={(e) => dec.setCategory(e.target.value)}>
              <option value="">Not tagged</option>
              {options.finding_categories.map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
            </select>
            {detail.finding_category_prefill ? <span className="hint">Suggested from the report.</span> : null}
          </div>
        </>
      ) : (
        <div className="field">
          <label htmlFor="reason">Reason</label>
          <select id="reason" value={dec.reason} onChange={(e) => dec.setReason(e.target.value)}>
            <option value="">Choose…</option>
            {reasons.map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}
          </select>
        </div>
      )}
      <div className="field">
        <label htmlFor="note">Note{dec.mode === "approve" && detail.note_required ? " (required: review flag)" : ""}</label>
        <textarea id="note" rows={2} maxLength={2000} value={dec.note} aria-describedby="note-hint"
          onChange={(e) => dec.setNote(e.target.value)} />
        <span id="note-hint" className="hint">{NOTE_WARNING}</span>
      </div>
      {dec.missing.length ? (
        <ul className="missing" aria-label="Still needed">
          {dec.missing.map((m) => <li key={m}>{m}</li>)}
        </ul>
      ) : null}
      {dec.error ? <Notice tone="bad">{dec.error}</Notice> : null}
      <button type="submit" className={dec.mode === "approve" ? "btn" : "btn btn-danger"}
        disabled={dec.busy || dec.missing.length > 0}>
        {dec.busy ? "Saving…" : MODES.find((m) => m.id === dec.mode)?.label.replace(/ \(.*\)$/, "")}
      </button>
    </form>
  );
}
