// Screenshots of every screen at 1440 px and 390 px, light and dark, as the role that uses it, after the
// walkthrough has filled the station (runs after the "flow" project). Each screen is also checked for planted
// identifiers and horizontal scroll. Review screens are shot inside the walkthrough, while records are pending.
import { expect, test, type Page } from "@playwright/test";
import { expectNoPlanted, shoot, signIn, type Role } from "./helpers";

interface Screen {
  name: string;
  to: string | ((ids: Ids) => string);
  ready: (page: Page) => Promise<void>;
}
interface Ids {
  job: string;
  record: string;
}

const heading = (name: string | RegExp) => async (page: Page) => {
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
};

const SCREENS: Record<Role, Screen[]> = {
  operator: [
    { name: "dashboard", to: "/#/", ready: heading("Dashboard") },
    { name: "new-job", to: "/#/jobs/new", ready: heading("New job") },
    { name: "jobs", to: "/#/jobs", ready: heading("Jobs") },
  ],
  reviewer: [
    { name: "dashboard", to: "/#/", ready: heading("Dashboard") },
    { name: "skip-spot-check", to: (i) => `/#/jobs/${i.job}/skips`, ready: heading(/Skip spot-check/) },
    { name: "records", to: "/#/records", ready: heading("Records") },
    { name: "record-detail", to: (i) => `/#/records/${i.record}`, ready: heading(/Record/) },
    { name: "releases", to: "/#/releases", ready: heading("Releases") },
  ],
  admin: [
    { name: "dashboard", to: "/#/", ready: heading("Dashboard") },
    { name: "admin-users", to: "/#/admin/users", ready: heading("Admin") },
    { name: "admin-settings", to: "/#/admin/settings", ready: heading("Admin") },
    { name: "breach-log", to: "/#/custodian/breaches", ready: heading("Governance") },
  ],
  custodian: [
    { name: "dashboard", to: "/#/", ready: heading("Dashboard") },
    { name: "job-reconciliation", to: (i) => `/#/jobs/${i.job}`, ready: heading(/Job/) },
    ...["ethics", "lists", "licensees", "reid", "breaches", "key"].map((s) => ({
      name: `governance-${s}`, to: `/#/custodian/${s}`, ready: heading("Governance"),
    })),
    { name: "audit", to: "/#/audit", ready: heading("Audit log") },
  ],
  auditor: [
    { name: "dashboard", to: "/#/", ready: heading("Dashboard") },
    { name: "audit", to: "/#/audit", ready: heading("Audit log") },
    { name: "records", to: "/#/records", ready: heading("Records") },
  ],
};

async function ids(page: Page): Promise<Ids> {
  const jobs = await (await page.request.get("/api/jobs")).json();
  const records = await (await page.request.get("/api/records")).json();
  const job = (Array.isArray(jobs) ? jobs : jobs.items)[0].job_id as string;
  return { job, record: records.items[0].record_id as string };
}

test("sign-in screen", async ({ page }) => {
  await page.goto("/#/");
  await expect(page.getByLabel("Username")).toBeVisible();
  await shoot(page, "login");
});

for (const role of Object.keys(SCREENS) as Role[]) {
  test(`${role} screens`, async ({ page }) => {
    await signIn(page, role);
    const known = role === "reviewer" || role === "custodian" ? await ids(page) : { job: "", record: "" };
    for (const s of SCREENS[role]) {
      await page.goto(typeof s.to === "string" ? s.to : s.to(known));
      await s.ready(page);
      await expectNoPlanted(page);
      await shoot(page, `${role}-${s.name}`);
    }
  });
}

test("reviewer new release stopped by the gate", async ({ page }) => {
  await signIn(page, "reviewer");
  await page.goto("/#/releases/new");
  await page.getByLabel("Licensee").selectOption("LIC-DEMO");
  await page.getByRole("button", { name: "Run gate and package" }).click();
  await expect(page.getByRole("heading", { name: /Release gate: \d+ checks? failed/ })).toBeVisible();
  await expect(page.locator(".gate-list li")).toHaveCount(11);
  await shoot(page, "reviewer-new-release-gate");
});
