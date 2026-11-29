import type { LiveJob } from "../../hooks/jobEvents";

interface Props {
  live: LiveJob;
  done: number;
  total: number;
}

// Live counters (SPEC §8): records, images, text regions masked, report redactions, failed.
export function JobCounters({ live, done, total }: Props) {
  const tiles = [
    { label: "Records done", value: `${done} / ${total}` },
    { label: "Images", value: live.images },
    { label: "Text regions masked", value: live.masked },
    { label: "Report redactions", value: live.redactions },
    { label: "Skipped", value: live.excluded + live.skipped },
    { label: "Failed", value: live.failed },
  ];
  return (
    <section aria-label="Job counters">
      <progress className="job-progress" max={Math.max(total, 1)} value={done} aria-label="Studies processed" />
      <div className="grid grid-stats job-counters" aria-live="polite">
        {tiles.map((t) => (
          <div key={t.label} className="card stat">
            <span className="stat-value">{t.value}</span>
            <span className="stat-label">{t.label}</span>
          </div>
        ))}
      </div>
      {live.reportsFound !== null ? (
        <p className="hint">
          Reports found: {live.reportsFound}. Reports not matched to a study: {live.reportsUnmatched ?? 0}.
        </p>
      ) : null}
    </section>
  );
}
