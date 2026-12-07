import { useState } from "react";
import { centreDecision, type PendingDetail } from "../../api/review";
import { navigate } from "../../app/router";
import { useAction } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";
import { Notice } from "../common/Notice";

// Face-near MR (rules 1.3, D-068): not defaced, so the Custodian accepts it as scanned or excludes it before a
// reviewer may approve it. Reviewers see only the waiting notice.
export function CentreDecisionPanel({ d, canDecide, onDone }: { d: PendingDetail; canDecide: boolean; onDone: () => void }) {
  const action = useAction();
  const [note, setNote] = useState("");
  const [password, setPassword] = useState("");
  if (!d.review_flags.includes("CENTRE_DECISION")) return null;
  if (d.centre_decision.decision === "accepted") {
    return <Notice tone="ok">The Custodian accepted this face-near MR as scanned. A reviewer may now approve it.</Notice>;
  }
  if (!canDecide) {
    return <Notice tone="warn">Face-near MR, not defaced: waiting for the Custodian to accept or exclude it before it can be approved.</Notice>;
  }
  const ready = note.trim().length > 0 && password.length > 0;
  async function decide(decision: "accept" | "exclude") {
    const done = await action.run(() => centreDecision(d.record_id, d.version, decision, note, password),
      () => (decision === "accept" ? "Accepted as scanned." : "Excluded by the centre."));
    setPassword("");
    if (done && decision === "exclude") navigate(`/review?done=${encodeURIComponent("Excluded by the centre.")}`);
    else if (done) onDone();
  }
  return (
    <section className="card section" aria-labelledby="cd-h">
      <h2 id="cd-h">Centre decision: face-near MR</h2>
      <p>This MR covers a face-near region and was not defaced; a face may be visible in the images. Accept it as
        scanned (the centre takes responsibility) or exclude it. It is released only after the ethics committee's
        amendment is recorded.</p>
      <div className="form-grid">
        <div className="field"><label htmlFor="cd-note">Note</label>
          <textarea id="cd-note" value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} /></div>
        <div className="field"><label htmlFor="cd-pw">Your password</label>
          <input id="cd-pw" type="password" autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} /></div>
      </div>
      <ActionNotice action={action} />
      <span className="actions">
        <button type="button" className="btn" disabled={action.busy || !ready} onClick={() => decide("accept")}>Accept as scanned</button>
        <button type="button" className="btn btn-danger" disabled={action.busy || !ready} onClick={() => decide("exclude")}>Exclude</button>
      </span>
    </section>
  );
}
