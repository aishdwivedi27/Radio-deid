// Rows of the per-folder table (SPEC §6.4, TR-ELIG-14): one per top-level input folder plus "(root)", then
// TOTAL. Two sources give the same rows: the live job summary (job owner, Admin; names from /folders) and
// reconciliation.csv (Custodian, Reviewer). T30/T33 check the screen against reconciliation.csv.
import type { FolderCounts, JobSummary } from "../../api/jobs";

export interface FolderRow {
  folder: string;
  found: number;
  processed: number;
  awaiting_review: number;
  auto_qa_failed: number;
  skipped: number;
  errors: number;
  with_report: number;
  without_report: number;
  balanced: boolean;
  total: boolean;
}

const pick = (f: FolderCounts, folder: string, total: boolean): FolderRow => ({
  folder, total, found: f.found, processed: f.processed, awaiting_review: f.awaiting_review,
  auto_qa_failed: f.auto_qa_failed, skipped: f.skipped, errors: f.errors, with_report: f.with_report,
  without_report: f.without_report, balanced: f.balanced,
});

export function rowsFromSummary(summary: JobSummary, names: Record<string, string>): FolderRow[] {
  const rows = summary.folders.map((f) => pick(f, names[f.key] ?? f.key, false));
  const sum = (k: keyof FolderCounts) => summary.folders.reduce((n, f) => n + Number(f[k]), 0);
  rows.push({
    folder: "TOTAL", total: true, found: sum("found"), processed: sum("processed"),
    awaiting_review: sum("awaiting_review"), auto_qa_failed: sum("auto_qa_failed"), skipped: sum("skipped"),
    errors: sum("errors"), with_report: sum("with_report"), without_report: sum("without_report"),
    balanced: summary.balanced,
  });
  return rows;
}

// RFC 4180 CSV: quoted fields, doubled quotes, CRLF or LF line ends.
export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') {
        field += '"';
        i += 1;
      } else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") {
      row.push(field);
      field = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i += 1;
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else field += c;
  }
  if (field || row.length) rows.push([...row, field]);
  return rows.filter((r) => r.length > 1 || r[0] !== "");
}

export function rowsFromCsv(text: string): FolderRow[] {
  const [head, ...body] = parseCsv(text.replace(/^\uFEFF/, ""));
  if (!head) return [];
  const col = (r: string[], name: string) => r[head.indexOf(name)] ?? "";
  const n = (r: string[], name: string) => Number(col(r, name)) || 0;
  return body.map((r) => ({
    folder: col(r, "folder"), total: col(r, "folder") === "TOTAL", found: n(r, "studies_found"),
    processed: n(r, "processed"), awaiting_review: n(r, "awaiting_review"), auto_qa_failed: n(r, "auto_qa_failed"),
    skipped: n(r, "skipped"), errors: n(r, "errors"), with_report: n(r, "with_report"),
    without_report: n(r, "without_report"), balanced: col(r, "balanced") === "yes",
  }));
}
