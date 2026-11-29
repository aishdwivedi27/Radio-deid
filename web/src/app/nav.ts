// Top navigation, filtered by the signed-in user's permissions (SPEC §2 via GET /api/auth/me).
export interface NavItem {
  to: string;
  label: string;
  anyOf?: string[]; // shown when the user holds any one of these permissions; absent = everyone
}

export const NAV: NavItem[] = [
  { to: "/", label: "Dashboard" },
  { to: "/jobs/new", label: "New job", anyOf: ["jobs.run"] },
  { to: "/jobs", label: "Jobs", anyOf: ["jobs.run", "exclusions.view"] },
  { to: "/review", label: "Review", anyOf: ["pending.view"] },
  { to: "/records", label: "Records", anyOf: ["records.view"] },
  { to: "/releases", label: "Releases", anyOf: ["releases.create"] },
  { to: "/custodian", label: "Governance", anyOf: ["ethics.configure", "breaches.manage"] },
  { to: "/admin", label: "Admin", anyOf: ["users.manage"] },
  { to: "/audit", label: "Audit log", anyOf: ["audit.view"] },
];

export function visibleNav(permissions: readonly string[]): NavItem[] {
  return NAV.filter((item) => !item.anyOf || item.anyOf.some((p) => permissions.includes(p)));
}

// "/jobs" is current for "/jobs/J1" but not for "/jobs/new", which has its own item.
export function isCurrent(item: NavItem, path: string, items: NavItem[]): boolean {
  if (item.to === "/") return path === "/";
  if (path !== item.to && !path.startsWith(`${item.to}/`)) return false;
  return !items.some((o) => o !== item && o.to.length > item.to.length && (path === o.to || path.startsWith(`${o.to}/`)));
}
