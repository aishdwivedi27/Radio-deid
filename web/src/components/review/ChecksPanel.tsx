import { CHECK_TEXT, FLAG_TEXT } from "./checkText";

type Results = Record<string, string>;

interface Props {
  auto: Results;
  consistency: Results;
  flags: string[];
}

function Row({ code, result }: { code: string; result: string }) {
  const tone = result === "pass" ? "ok" : result === "fail" ? "bad" : "neutral";
  const mark = result === "pass" ? "✓" : result === "fail" ? "✗" : "–";
  return (
    <li className="check-row">
      <span className={`chip chip-${tone}`}>
        <span aria-hidden="true">{mark}</span> {code} {result}
      </span>
      <span>{CHECK_TEXT[code] ?? code}</span>
    </li>
  );
}

const sorted = (r: Results) => Object.entries(r).sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }));

// A1-A7 and C1-C8 with pass / fail and what each one means; review flags first (SPEC §6.1, §3.2).
export function ChecksPanel({ auto, consistency, flags }: Props) {
  const failed = [...Object.values(auto), ...Object.values(consistency)].filter((v) => v === "fail").length;
  return (
    <section aria-labelledby="checks-h" className="card section">
      <div className="panel-head">
        <h2 id="checks-h">Checks</h2>
        {failed ? <span className="chip chip-bad">{failed} failed</span> : <span className="chip chip-ok">all pass</span>}
      </div>
      {flags.map((f) => (
        <p key={f} className="flag">
          <span className="chip chip-warn">⚑ {f}</span> {FLAG_TEXT[f] ?? "Check this record closely."}
        </p>
      ))}
      <h3>Automatic checks</h3>
      <ul className="check-list">
        {sorted(auto).map(([code, result]) => <Row key={code} code={code} result={result} />)}
      </ul>
      <h3>Consistency checks</h3>
      <ul className="check-list">
        {sorted(consistency).map(([code, result]) => <Row key={code} code={code} result={result} />)}
      </ul>
    </section>
  );
}
