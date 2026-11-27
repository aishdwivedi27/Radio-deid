import { useSession } from "../../app/session";

const LINKS: { to: string; label: string; perm: string }[] = [
  { to: "/jobs/new", label: "Start a new job", perm: "jobs.run" },
  { to: "/review", label: "Open the review queue", perm: "records.review" },
  { to: "/records", label: "Browse finalised records", perm: "records.view" },
  { to: "/releases/new", label: "Create a release", perm: "releases.create" },
  { to: "/custodian/ethics", label: "Ethics configuration", perm: "ethics.configure" },
  { to: "/custodian/lists", label: "Import a patient list", perm: "lists.import" },
  { to: "/custodian/breaches", label: "Breach log", perm: "breaches.manage" },
  { to: "/admin/users", label: "Manage users", perm: "users.manage" },
  { to: "/admin/settings", label: "Technical settings", perm: "settings.technical" },
  { to: "/audit", label: "Audit log", perm: "audit.view" },
];

// Shortcuts for the signed-in user's role(s).
export function QuickLinks() {
  const { can } = useSession();
  const links = LINKS.filter((l) => can(l.perm));
  return (
    <section aria-label="Quick links" className="card section">
      <h2>Quick links</h2>
      <ul className="link-list">
        {links.map((l) => (
          <li key={l.to}>
            <a href={`#${l.to}`}>{l.label}</a>
          </li>
        ))}
      </ul>
    </section>
  );
}
