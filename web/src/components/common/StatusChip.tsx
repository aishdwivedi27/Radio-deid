// A status word with a colour. The colour is never the only signal: the text is always shown.
type ChipTone = "ok" | "warn" | "bad" | "neutral";

const TONE: Record<string, ChipTone> = {
  finished: "ok",
  finalised: "ok",
  approved: "ok",
  pass: "ok",
  awaiting_review: "warn",
  cancelling: "warn",
  cancelled: "warn",
  rejected: "warn",
  auto_qa_failed: "bad",
  reconcile_failed: "bad",
  failed: "bad",
  fail: "bad",
};

export function statusLabel(status: string): string {
  if (status === "auto_qa_failed") return "auto-QA failed";
  return status.replace(/_/g, " ");
}

export function StatusChip({ status }: { status: string }) {
  return <span className={`chip chip-${TONE[status] ?? "neutral"}`}>{statusLabel(status)}</span>;
}
