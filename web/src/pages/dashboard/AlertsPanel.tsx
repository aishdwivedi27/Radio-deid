import type { Dashboard } from "../../api/dashboard";
import { Notice, type Tone } from "../../components/common/Notice";

// 72-hour EC notification countdown for open breaches and licence expiry reminders (SPEC §14).
export function AlertsPanel({ data }: { data: Dashboard }) {
  const breaches = data.breaches;
  const expiries = data.licence_expiries ?? [];
  if (!breaches?.open_breaches.length && !breaches?.releases_paused && !expiries.length) return null;
  return (
    <section aria-label="Alerts" className="card section">
      <h2>Alerts</h2>
      {breaches?.releases_paused ? <Notice tone="warn">All releases are paused by the Custodian.</Notice> : null}
      {breaches?.open_breaches.map((b) => (
        <Notice key={b.breach_id} tone={breachTone(b.hours_left, b.ec_notified)}>
          Breach BR-{b.breach_id}: {breachText(b.hours_left, b.ec_notified)}{" "}
          <a href="#/custodian/breaches">Open the breach log</a>
        </Notice>
      ))}
      {expiries.map((l) => (
        <Notice key={l.licensee_id} tone={l.expired ? "bad" : "warn"}>
          Licence of {l.licensee_id} {l.expired ? "expired on" : "expires on"} {l.licence_expiry}.
          {l.expired ? " Releases to this licensee are blocked." : ""}
        </Notice>
      ))}
    </section>
  );
}

export function breachText(hoursLeft: number | null, notified: boolean): string {
  if (notified || hoursLeft === null) return "EC notified; the breach is still open.";
  if (hoursLeft < 0) return `EC notification overdue by ${Math.abs(hoursLeft).toFixed(1)} hours.`;
  return `${hoursLeft.toFixed(1)} hours left to notify the EC (72-hour deadline).`;
}

function breachTone(hoursLeft: number | null, notified: boolean): Tone {
  if (notified || hoursLeft === null) return "info";
  return hoursLeft < 24 ? "bad" : "warn";
}
