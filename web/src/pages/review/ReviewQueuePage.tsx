import { useState } from "react";
import { listPending, type BatchResult, type PendingItem } from "../../api/review";
import { useLocation } from "../../app/router";
import { useSession } from "../../app/session";
import { formatWhen } from "../../components/common/format";
import { ErrorNotice, Notice } from "../../components/common/Notice";
import { StatusChip } from "../../components/common/StatusChip";
import "../../components/review/review.css";
import { useApi } from "../../hooks/useApi";
import { BatchApprove, BatchOutcome } from "./BatchApprove";

// Why a record cannot go into a batch approval (SPEC §6.3): flagged and auto-QA-failed records are decided one
// by one, and nobody approves their own job while separation of duties is on.
export function batchBlock(p: PendingItem): string | null {
  if (p.self_review_blocked) return "You started this job";
  if (p.state === "auto_qa_failed") return "Auto-QA failed";
  if (p.review_flags.length) return "Review flag: open it";
  return null;
}

export function ReviewQueuePage() {
  const { can } = useSession();
  const { query } = useLocation();
  const state = query.get("status");
  const list = useApi(() => listPending(state), [state]);
  const [picked, setPicked] = useState<string[]>([]);
  const [batch, setBatch] = useState<BatchResult | null>(null);
  const rows = list.data ?? [];
  const canReview = can("records.review");
  const toggle = (rid: string, on: boolean) => setPicked((p) => (on ? [...p, rid] : p.filter((r) => r !== rid)));
  return (
    <>
      <div className="page-head">
        <h1>Review queue</h1>
        <span className="actions">
          <a className="btn btn-secondary" aria-current={!state ? "page" : undefined} href="#/review">All</a>
          <a className="btn btn-secondary" aria-current={state === "auto_qa_failed" ? "page" : undefined}
            href="#/review?status=auto_qa_failed">Auto-QA failed</a>
        </span>
      </div>
      {query.get("done") ? <Notice tone="ok">{query.get("done")}</Notice> : null}
      {batch ? <BatchOutcome result={batch} /> : null}
      <ErrorNotice error={list.error} />
      {list.data && !rows.length ? <p className="hint">Nothing is waiting for review.</p> : null}
      {rows.length ? <QueueTable rows={rows} picked={picked} canReview={canReview} onToggle={toggle} /> : null}
      {canReview && picked.length ? (
        <BatchApprove rows={rows.filter((r) => picked.includes(r.record_id))}
          onDone={(r) => { setBatch(r); setPicked([]); list.reload(); }} />
      ) : null}
    </>
  );
}

interface TableProps {
  rows: PendingItem[];
  picked: string[];
  canReview: boolean;
  onToggle: (rid: string, on: boolean) => void;
}

function QueueTable({ rows, picked, canReview, onToggle }: TableProps) {
  return (
    <div className="table-wrap card">
      <table className="queue">
        <caption className="visually-hidden">Records waiting for review, oldest first</caption>
        <thead>
          <tr>
            {canReview ? <th scope="col"><span className="visually-hidden">Select for batch approval</span></th> : null}
            <th scope="col">Record</th>
            <th scope="col">Status</th>
            <th scope="col">Modality / body part</th>
            <th scope="col" className="num">Images</th>
            <th scope="col">Report</th>
            <th scope="col">Flags</th>
            <th scope="col">Created</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => {
            const block = batchBlock(p);
            return (
              <tr key={p.record_id}>
                {canReview ? (
                  <td>
                    <input type="checkbox" aria-label={`Select ${p.record_id}`} disabled={block !== null}
                      title={block ?? undefined} checked={picked.includes(p.record_id)}
                      onChange={(e) => onToggle(p.record_id, e.target.checked)} />
                  </td>
                ) : null}
                <td><a className="mono" href={`#/review/${p.record_id}`}>{p.record_id}</a></td>
                <td><StatusChip status={p.state} /></td>
                <td>{(p.modalities ?? []).join("/")} {p.body_part ?? ""}</td>
                <td className="num">{p.n_images ?? 0}</td>
                <td>{p.report_present ? "Yes" : "No report"}</td>
                <td>{p.review_flags.map((f) => <span key={f} className="chip chip-warn">{f}</span>)}
                  {p.self_review_blocked ? <span className="hint"> your job</span> : null}</td>
                <td>{formatWhen(p.created_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
