import type { Action } from "../../hooks/useAction";
import { Notice } from "./Notice";

// The outcome of a useAction call: the station's error, or what was done.
export function ActionNotice({ action }: { action: Action }) {
  if (action.error) return <Notice tone="bad">{action.error}</Notice>;
  if (action.done) return <Notice tone="ok">{action.done}</Notice>;
  return null;
}

export const FREE_TEXT_WARNING =
  "Do not type patient names, ID numbers, dates of birth, phone numbers or addresses here. This text is stored in the station and the audit log.";
