import { describe, expect, it } from "vitest";
import { isCurrent, visibleNav } from "./nav";
import { resolve } from "./routes";

// The permissions GET /api/auth/me returns for each role (SPEC §2).
const ROLE_PERMS: Record<string, string[]> = {
  admin: ["breaches.manage", "jobs.run", "pending.view", "records.review", "records.view", "releases.create",
    "settings.technical", "users.manage"],
  custodian: ["audit.view", "breaches.manage", "custodian.grant", "ethics.configure", "exclusions.view", "key.manage",
    "licensees.manage", "lists.import", "records.view", "reid.record"],
  operator: ["jobs.run", "pending.view", "records.view"],
  reviewer: ["exclusions.view", "pending.view", "records.review", "records.view", "releases.create"],
  auditor: ["audit.view", "records.view"],
};

const labels = (role: string) => visibleNav(ROLE_PERMS[role]).map((i) => i.label);

describe("navigation by role", () => {
  it("shows each role only its screens", () => {
    expect(labels("operator")).toEqual(["Dashboard", "New job", "Jobs", "Review", "Records"]);
    expect(labels("reviewer")).toEqual(["Dashboard", "Jobs", "Review", "Records", "Releases"]); // D-053
    expect(labels("auditor")).toEqual(["Dashboard", "Records", "Audit log"]);
    expect(labels("custodian")).toEqual(["Dashboard", "Jobs", "Records", "Governance", "Audit log"]);
    expect(labels("admin")).toEqual(["Dashboard", "New job", "Jobs", "Review", "Records", "Releases", "Governance", "Admin"]);
  });

  it("guards routes by permission", () => {
    expect(resolve("/admin/users", ROLE_PERMS.operator).allowed).toBe(false);
    expect(resolve("/admin/users", ROLE_PERMS.admin).allowed).toBe(true);
    expect(resolve("/audit", ROLE_PERMS.admin).allowed).toBe(false); // SPEC §2: Custodian + Auditor (X15)
    expect(resolve("/review/S7DB2DCB7C0A0", ROLE_PERMS.reviewer).params).toEqual({ rid: "S7DB2DCB7C0A0" });
    expect(resolve("/jobs/new", ROLE_PERMS.operator).route?.title).toBe("New job");
    expect(resolve("/nowhere", ROLE_PERMS.admin).route).toBeNull();
  });

  it("marks one current item", () => {
    const items = visibleNav(ROLE_PERMS.operator);
    const current = (path: string) => items.filter((i) => isCurrent(i, path, items)).map((i) => i.label);
    expect(current("/")).toEqual(["Dashboard"]);
    expect(current("/jobs/new")).toEqual(["New job"]);
    expect(current("/jobs/J20260101-000000-0000")).toEqual(["Jobs"]);
  });
});
