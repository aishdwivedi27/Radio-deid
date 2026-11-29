import type { ReactNode } from "react";
import { DashboardPage } from "../pages/dashboard/DashboardPage";
import { JobProgressPage } from "../pages/jobs/JobProgressPage";
import { JobsListPage } from "../pages/jobs/JobsListPage";
import { NewJobPage } from "../pages/jobs/NewJobPage";
import { SkipSpotCheckPage } from "../pages/jobs/SkipSpotCheckPage";
import { ReviewQueuePage } from "../pages/review/ReviewQueuePage";
import { ReviewRecordPage } from "../pages/review/ReviewRecordPage";
import { PlaceholderPage } from "../pages/PlaceholderPage";
import { RecordDetailPage } from "../pages/records/RecordDetailPage";
import { RecordsPage } from "../pages/records/RecordsPage";
import { matchPath } from "./router";

export interface RouteDef {
  pattern: string;
  title: string;
  anyOf?: string[]; // permissions; absent = any signed-in user
  render: (params: Record<string, string>) => ReactNode;
}

const later = (title: string) => () => <PlaceholderPage title={title} />;

// Screens and the roles that see them (Phase 6 plan, SPEC §2). The server checks every call again.
export const ROUTES: RouteDef[] = [
  { pattern: "/", title: "Dashboard", render: () => <DashboardPage /> },
  { pattern: "/jobs/new", title: "New job", anyOf: ["jobs.run"], render: () => <NewJobPage /> },
  { pattern: "/jobs", title: "Jobs", anyOf: ["jobs.run", "exclusions.view"], render: () => <JobsListPage /> },
  {
    pattern: "/jobs/:jobId", title: "Job progress", anyOf: ["jobs.run", "exclusions.view"],
    render: (p) => <JobProgressPage key={p.jobId} jobId={p.jobId} />,
  },
  {
    pattern: "/jobs/:jobId/skips", title: "Skip spot-check", anyOf: ["exclusions.view"],
    render: (p) => <SkipSpotCheckPage key={p.jobId} jobId={p.jobId} />,
  },
  { pattern: "/review", title: "Review queue", anyOf: ["pending.view"], render: () => <ReviewQueuePage /> },
  {
    pattern: "/review/:rid", title: "Review record", anyOf: ["pending.view"],
    render: (p) => <ReviewRecordPage key={p.rid} rid={p.rid} />,
  },
  { pattern: "/records", title: "Records", anyOf: ["records.view"], render: () => <RecordsPage /> },
  {
    pattern: "/records/:rid", title: "Record detail", anyOf: ["records.view"],
    render: (p) => <RecordDetailPage key={p.rid} rid={p.rid} />,
  },
  { pattern: "/releases", title: "Releases", anyOf: ["releases.create"], render: later("Releases") },
  { pattern: "/releases/new", title: "New release", anyOf: ["releases.create"], render: later("New release") },
  { pattern: "/custodian", title: "Governance", anyOf: ["ethics.configure", "breaches.manage"], render: later("Governance") },
  { pattern: "/custodian/:section", title: "Governance", anyOf: ["ethics.configure", "breaches.manage"], render: later("Governance") },
  { pattern: "/admin", title: "Admin", anyOf: ["users.manage"], render: later("Admin") },
  { pattern: "/admin/:section", title: "Admin", anyOf: ["users.manage"], render: later("Admin") },
  { pattern: "/audit", title: "Audit log", anyOf: ["audit.view"], render: later("Audit log") },
];

export interface Resolved {
  route: RouteDef | null;
  params: Record<string, string>;
  allowed: boolean;
}

export function resolve(path: string, permissions: readonly string[]): Resolved {
  for (const route of ROUTES) {
    const params = matchPath(route.pattern, path);
    if (params) {
      const allowed = !route.anyOf || route.anyOf.some((p) => permissions.includes(p));
      return { route, params, allowed };
    }
  }
  return { route: null, params: {}, allowed: false };
}
