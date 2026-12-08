import { useEffect, useRef } from "react";
import { ApiError } from "../../api/http";
import { getPending, getReviewOptions, listPending, viewerLink, type PendingDetail, type ReviewOptions } from "../../api/review";
import { navigate, useLocation } from "../../app/router";
import { useSession } from "../../app/session";
import { ErrorNotice, Notice } from "../../components/common/Notice";
import { StatusChip } from "../../components/common/StatusChip";
import { AppendPreview } from "../../components/review/AppendPreview";
import { ApprovalForm } from "../../components/review/ApprovalForm";
import { CentreDecisionPanel } from "../../components/review/CentreDecisionPanel";
import { ChecksPanel } from "../../components/review/ChecksPanel";
import { ImageStrip } from "../../components/review/ImageStrip";
import { ReportPanel } from "../../components/review/ReportPanel";
import "../../components/review/review.css";
import { useDecision, type Decision } from "../../components/review/useDecision";
import { useApi } from "../../hooks/useApi";

// Review record, the core screen (SPEC §6.3): images labelled with image_id, redacted report, checks A1-A7 and
// C1-C8, what will be appended, and the decision. Keys: A approve, R reject, J next, K previous.
export function ReviewRecordPage({ rid }: { rid: string }) {
  const detail = useApi(() => getPending(rid), [rid]);
  const options = useApi(getReviewOptions);
  const queue = useApi(() => listPending(), [rid]);
  const ids = (queue.data ?? []).map((p) => p.record_id);
  const at = ids.indexOf(rid);
  if (detail.error) return <><QueueLink /><ErrorNotice error={detail.error} /></>;
  if (!detail.data || !options.data) return <p className="hint">Loading…</p>;
  return <Loaded key={`${rid}-${detail.data.version}`} d={detail.data} options={options.data} ids={ids} at={at}
    onReload={detail.reload} />;
}

const QueueLink = () => <a href="#/review">← Review queue</a>;

interface LoadedProps {
  d: PendingDetail;
  options: ReviewOptions;
  ids: string[];
  at: number;
  onReload: () => void;
}

function Loaded({ d, options, ids, at, onReload }: LoadedProps) {
  const { can } = useSession();
  const { query } = useLocation();
  const dec = useDecision(d);
  const canReview = can("records.review");
  const next = at >= 0 ? ids[at + 1] : undefined;
  const prev = at > 0 ? ids[at - 1] : undefined;

  async function submit() {
    const message = await dec.submit();
    if (!message) return;
    const after = ids.filter((r) => r !== d.record_id)[Math.max(at, 0)] ?? null;
    navigate(`${after ? `/review/${after}` : "/review"}?done=${encodeURIComponent(message)}`);
  }

  useShortcuts(dec, canReview, submit, next, prev);
  const qa = (d.append_preview.record.json.qa ?? {}) as { auto_checks?: Record<string, string>;
    consistency_checks?: Record<string, string> };
  const row = d.append_preview.record.json as { patient_code?: string; modalities?: string[]; body_part?: string };
  return (
    <>
      <div className="page-head review-head">
        <QueueLink />
        <h1>
          Record <span className="mono">{d.record_id}</span>
        </h1>
        <StatusChip status={d.state} />
        <span className="hint">
          Patient <span className="mono">{row.patient_code}</span> · {(row.modalities ?? []).join("/")} {row.body_part} · v{d.version}
          {at >= 0 ? ` · ${at + 1} of ${ids.length}` : ""}
        </span>
        <span className="actions">
          <a className="btn btn-secondary" aria-disabled={!prev} href={prev ? `#/review/${prev}` : undefined}>Previous (K)</a>
          <a className="btn btn-secondary" aria-disabled={!next} href={next ? `#/review/${next}` : undefined}>Next (J)</a>
        </span>
      </div>
      {query.get("done") ? <Notice tone="ok">{query.get("done")}</Notice> : null}
      {d.hold_reason ? <Notice tone="warn">Held: {d.hold_reason}</Notice> : null}
      <CentreDecisionPanel d={d} canDecide={can("records.centre_decide")} onDone={onReload} />
      <div className="review-grid">
        <div className="review-main">
          <ImageStrip images={d.images} viewed={dec.viewed} needFullView={d.full_view_required} onFullView={dec.markViewed}
            onOpenViewer={() => openDicom(d.record_id)} />
          <AppendPreview preview={d.append_preview} />
        </div>
        <div className="review-side">
          <ChecksPanel auto={qa.auto_checks ?? {}} consistency={qa.consistency_checks ?? {}} flags={d.review_flags} />
          <ReportPanel detail={d} />
        </div>
      </div>
      {canReview ? <ApprovalForm detail={d} options={options} decision={dec} onSubmit={submit} />
        : <p className="hint">Only a Reviewer or Admin can decide on this record.</p>}
    </>
  );
}

function useShortcuts(dec: Decision, canReview: boolean, submit: () => void, next?: string, prev?: string) {
  const latest = useRef({ dec, canReview, submit, next, prev });
  useEffect(() => {
    latest.current = { dec, canReview, submit, next, prev };
  });
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement | null;
      if (e.ctrlKey || e.metaKey || e.altKey || (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      if (document.querySelector('[role="dialog"][aria-modal="true"]')) return; // full-size viewer open
      const s = latest.current;
      const key = e.key.toLowerCase();
      if (key === "j" && s.next) navigate(`/review/${s.next}`);
      else if (key === "k" && s.prev) navigate(`/review/${s.prev}`);
      else if (key === "a" && s.canReview) {
        if (s.dec.mode === "approve" && !s.dec.missing.length) s.submit();
        else s.dec.setMode("approve");
      } else if (key === "r" && s.canReview) {
        s.dec.setMode("reject");
        window.setTimeout(() => document.getElementById("reason")?.focus(), 0);
      } else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

// Opens the record in the local OHIF viewer (D-071) in a new tab; resolves to a message to show. The tab is
// opened before the request so the browser does not block it as a pop-up.
async function openDicom(rid: string): Promise<string> {
  const tab = window.open("", "_blank");
  try {
    const { url } = await viewerLink(rid);
    if (!tab) return "Allow pop-ups for this page to open the DICOM viewer.";
    tab.opener = null;
    tab.location.href = url;
    return "Opened in the DICOM viewer (new tab).";
  } catch (e) {
    tab?.close();
    return e instanceof ApiError ? e.message : "Could not open the DICOM viewer.";
  }
}
