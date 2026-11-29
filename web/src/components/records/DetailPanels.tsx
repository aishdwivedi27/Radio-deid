import type { Badge, RecordVersion } from "../../api/records";
import { formatWhen } from "../common/format";
import { Notice } from "../common/Notice";
import { CHECK_TEXT } from "../review/checkText";

const BADGE_TEXT = {
  green: "Consistent: C1–C8 pass on the output folder now",
  red: "Inconsistent: the output folder no longer matches",
  withdrawn: "Withdrawn: the record was removed from the output folder",
} as const;
const BADGE_TONE = { green: "ok", red: "bad", withdrawn: "warn" } as const;

// The live consistency badge: C1-C8 re-run on output/records/<rid> when the page loads (SPEC §3.2).
export function BadgePanel({ badge }: { badge: Badge }) {
  const checks = Object.entries(badge.checks).sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }));
  return (
    <section className="card section" aria-labelledby="badge-h">
      <div className="panel-head">
        <h2 id="badge-h">Consistency</h2>
        <span className={`chip chip-${BADGE_TONE[badge.status]}`}>{badge.status === "green" ? "✓" : "✗"} {badge.status}</span>
      </div>
      <p>{BADGE_TEXT[badge.status]}</p>
      {badge.findings.length ? (
        <Notice tone="bad">
          <ul className="badge-findings">
            {badge.findings.map((f, i) => <li key={i}><strong>{f.check}</strong>: {f.message}</li>)}
          </ul>
        </Notice>
      ) : null}
      {checks.length ? (
        <ul className="check-list">
          {checks.map(([code, result]) => (
            <li key={code} className="check-row">
              <span className={`chip chip-${result === "pass" ? "ok" : result === "fail" ? "bad" : "neutral"}`}>{code} {result}</span>
              <span>{CHECK_TEXT[code] ?? code}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

interface TimelineProps {
  versions: RecordVersion[];
  current: number | null;
  reviewers: Record<string, string>;
  categories: Record<string, string>;
}

// Every finalised version, newest first; the current one is marked.
export function VersionsTimeline({ versions, current, reviewers, categories }: TimelineProps) {
  const sorted = [...versions].sort((a, b) => b.version - a.version);
  return (
    <section className="card section" aria-labelledby="versions-h">
      <h2 id="versions-h">Versions</h2>
      <ol className="timeline">
        {sorted.map((v) => {
          const n = Number((v.row as { n_images?: number }).n_images ?? 0);
          return (
            <li key={v.version} className={v.version === current ? "current" : undefined}>
              <strong>v{v.version}</strong>{v.version === current ? " (current)" : ""} · {formatWhen(v.finalised_at)}
              <br />
              <span className="hint">
                {n} image{n === 1 ? "" : "s"} · {v.finding_category ? categories[v.finding_category] ?? v.finding_category : "no category"}
                {" · reviewed by "}{v.reviewer_id ? reviewers[v.reviewer_id] ?? v.reviewer_id : "—"}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export function TextPanel({ id, title, text, label }: { id: string; title: string; text: string; label: string }) {
  return (
    <section className="card section" aria-labelledby={`${id}-h`}>
      <h2 id={`${id}-h`}>{title}</h2>
      <pre className="report-text" tabIndex={0} aria-label={label}>{text}</pre>
    </section>
  );
}
