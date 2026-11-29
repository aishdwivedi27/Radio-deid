import type { PendingDetail } from "../../api/review";
import { Notice } from "../common/Notice";
import { OCR_BANNER, reportBadge } from "./checkText";

// The redacted report with its header block (Record ID, Patient code) and a source badge, or the no-report
// banner for an image-only record (TR-REV-06).
export function ReportPanel({ detail }: { detail: PendingDetail }) {
  const { report } = detail;
  return (
    <section aria-labelledby="report-h" className="card section">
      <div className="panel-head">
        <h2 id="report-h">Report</h2>
        {report.present ? (
          <span className="chip chip-neutral">{reportBadge(report.source_format, report.extraction)}</span>
        ) : null}
      </div>
      {detail.no_report ? (
        <Notice tone="warn">{detail.banner_text ?? "No report — report-based exclusion rules were not applied."}</Notice>
      ) : (
        <>
          {report.extraction === "ocr" ? <Notice tone="warn">{OCR_BANNER}</Notice> : null}
          <pre className="report-text" tabIndex={0} aria-label="Redacted report text">
            {report.text ?? "The report file is missing."}
          </pre>
        </>
      )}
    </section>
  );
}
