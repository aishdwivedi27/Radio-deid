import { useState, type KeyboardEvent } from "react";
import type { AppendPreview as Preview } from "../../api/review";

const TABS = [
  { id: "rec-json", label: "Record JSON" },
  { id: "rec-csv", label: "Record CSV" },
  { id: "img-json", label: "Image JSON" },
  { id: "img-csv", label: "Image CSV" },
] as const;

type TabId = (typeof TABS)[number]["id"];

function body(p: Preview, tab: TabId): string {
  switch (tab) {
    case "rec-json":
      return JSON.stringify(p.record.json, null, 2);
    case "rec-csv":
      return `${p.record.csv_header}\n${p.record.csv_row}`;
    case "img-json":
      return p.images.json.map((r) => JSON.stringify(r)).join("\n");
    default:
      return [p.images.csv_header, ...p.images.csv_rows].join("\n");
  }
}

// "What will be appended": the record row and image rows exactly as the API returns them (SPEC §5.3).
export function AppendPreview({ preview }: { preview: Preview }) {
  const [tab, setTab] = useState<TabId>("rec-json");
  const index = TABS.findIndex((t) => t.id === tab);

  function onKey(e: KeyboardEvent) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = TABS[(index + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length];
    setTab(next.id);
    document.getElementById(`tab-${next.id}`)?.focus();
  }

  return (
    <section aria-labelledby="append-h" className="card section">
      <h2 id="append-h">What will be appended</h2>
      <div role="tablist" aria-label="Rows to append" className="tabs" onKeyDown={onKey}>
        {TABS.map((t) => (
          <button key={t.id} id={`tab-${t.id}`} type="button" role="tab" aria-selected={t.id === tab}
            aria-controls="append-panel" tabIndex={t.id === tab ? 0 : -1} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      <pre id="append-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="append-body" tabIndex={0}>
        {body(preview, tab)}
      </pre>
      <p className="hint">Filled in at approval: {preview.filled_at_approval.join(", ")}.</p>
    </section>
  );
}
