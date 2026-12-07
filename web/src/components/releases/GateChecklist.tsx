import type { GateCounts, GateResult } from "../../api/releases";

// What each gate check means (SPEC §13.3). The station decides; this text only explains the result.
export const GATE_TEXT: Record<string, string> = {
  G1: "Ethics approval recorded and active (attested by the Custodian; letter held on file).",
  G2: "Opt-out notice and window: kept by the centre outside the app (CR-02).",
  G3: "Opt-out list: kept by the centre outside the app (CR-02).",
  G4: "Licensee has a DAC reference and date; licence not expired.",
  G5: "First release to this licensee: EC notified on or before today.",
  G6: "Every modality in the cohort has a passed re-identification test.",
  G7: "Flags re-applied; no withdrawn, excluded or flagged record.",
  G8: "Small-group suppression: no group smaller than k.",
  G9: "Inside the approved cohort; count within the cap.",
  G10: "Every record passed A1-A7 and C1-C8 and was approved.",
  G11: "Export type matches the channel and licensee type.",
};
const TONE = { pass: "ok", fail: "bad", "n/a": "neutral" } as const;

// The gate report G1-G11: result, meaning and the station's reason, with the cohort counts.
export function GateChecklist({ gate, counts }: { gate: GateResult[]; counts?: GateCounts }) {
  const failed = gate.filter((g) => g.result === "fail").length;
  return (
    <section className="card section" aria-labelledby="gate-h">
      <h2 id="gate-h">{failed ? `Release gate: ${failed} check${failed === 1 ? "" : "s"} failed` : "Release gate: all checks passed"}</h2>
      {counts ? (
        <p className="hint">
          Records in cohort: {counts.records} · withheld as small groups: {counts.small_group_suppressed} · withdrawn or flagged left out: {counts.withdrawn_excluded}
        </p>
      ) : null}
      <ul className="gate-list">
        {gate.map((g) => (
          <li key={g.check}>
            <span><strong>{g.check}</strong> <span className={`chip chip-${TONE[g.result]}`}>{g.result}</span></span>
            <span>{GATE_TEXT[g.check] ?? ""}{g.reason ? <><br /><span className="hint">{g.reason}</span></> : null}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
