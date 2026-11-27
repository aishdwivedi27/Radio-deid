import type { ReactNode } from "react";

export type Tone = "info" | "ok" | "warn" | "bad";

// A message box. Errors and outcomes are announced to screen readers (role alert / status).
export function Notice({ tone = "info", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <div className={`notice notice-${tone}`} role={tone === "bad" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function ErrorNotice({ error }: { error: Error | null | undefined }) {
  if (!error) return null;
  return <Notice tone="bad">{error.message}</Notice>;
}
