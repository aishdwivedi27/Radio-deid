// State of one review decision: the required checkboxes, finding category, note and full-size views, what is
// still missing before Approve is allowed, and the approve / reject / exclude calls. The server checks it all
// again (SPEC §6.3, TR-REV-02, TR-REV-05); this only explains what is missing before the click.
import { useState } from "react";
import { approveRecord, excludeRecord, rejectRecord, type PendingDetail } from "../../api/review";

export type Mode = "approve" | "reject" | "exclude";

export interface Decision {
  mode: Mode;
  setMode: (m: Mode) => void;
  ticked: Record<string, boolean>;
  tick: (code: string, on: boolean) => void;
  category: string;
  setCategory: (c: string) => void;
  note: string;
  setNote: (n: string) => void;
  reason: string;
  setReason: (r: string) => void;
  viewed: Set<string>;
  markViewed: (imageId: string) => void;
  missing: string[];
  busy: boolean;
  error: string | null;
  submit: () => Promise<string | null>; // the outcome message, or null when refused
}

export function missingFor(d: PendingDetail, ticked: Record<string, boolean>, category: string, note: string,
  viewed: Set<string>): string[] {
  const out = d.required_checks.filter((c) => !ticked[c.code]).map((c) => `Tick: ${c.label}`);
  if (!category) out.push("Choose a finding category");
  if (d.note_required && !note.trim()) out.push("Write a note (this record has a review flag)");
  if (d.full_view_required) {
    const unseen = d.images.filter((i) => i.new && !viewed.has(i.image_id)).map((i) => i.image_id);
    if (unseen.length) out.push(`Open at full size: ${unseen.join(", ")}`);
  }
  if (d.state === "auto_qa_failed") out.push("Auto-QA failed: this record can only be rejected or excluded");
  if (d.self_review_blocked) out.push("You started this job: another reviewer must approve it");
  return out;
}

export function useDecision(d: PendingDetail): Decision {
  const [mode, setMode] = useState<Mode>("approve");
  const [ticked, setTicked] = useState<Record<string, boolean>>({});
  const [category, setCategory] = useState(d.finding_category_prefill ?? "");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [opened, setOpened] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const viewed = new Set([...d.viewed_full, ...opened]);
  const missing = mode === "approve" ? missingFor(d, ticked, category, note, viewed) : reasonMissing(reason, note);

  async function submit(): Promise<string | null> {
    if (missing.length || busy) return null;
    setBusy(true);
    setError(null);
    try {
      if (mode === "approve") await approveRecord(d.record_id, d.version, category, ticked, note.trim());
      else if (mode === "reject") await rejectRecord(d.record_id, d.version, reason, note.trim());
      else await excludeRecord(d.record_id, d.version, reason, note.trim());
      return `${d.record_id} ${mode === "approve" ? "approved and finalised" : `${mode}ed`}.`;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      return null;
    } finally {
      setBusy(false);
    }
  }

  return {
    mode, setMode: (m) => { setMode(m); setError(null); }, ticked,
    tick: (code, on) => setTicked((t) => ({ ...t, [code]: on })), category, setCategory, note, setNote, reason,
    setReason, viewed, markViewed: (id) => setOpened((o) => (o.includes(id) ? o : [...o, id])), missing, busy,
    error, submit,
  };
}

function reasonMissing(reason: string, note: string): string[] {
  if (!reason) return ["Choose a reason"];
  if (reason.toLowerCase() === "other" && !note.trim()) return ["Write a note for reason Other"];
  return [];
}
