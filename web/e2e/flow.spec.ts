// Phase 6 end-to-end walkthrough, one role at a time, on the synthetic sample inbox (prompt "Tests" 1-4):
// the operator uploads the inbox and 4 records reach "awaiting review"; the reviewer checks that the image IDs
// shown match the rows to append, approves 3 and rejects 1; the Records list and the CSV hold 3; governance
// actions by the Custodian and the reviews are all in the audit log the auditor sees.
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { expectNoPlanted, shoot, signIn } from "./helpers";

const INBOX = path.join(import.meta.dirname, ".run", "inbox");

test.describe.serial("four roles, one inbox", () => {
  test("operator uploads the sample inbox and 4 records reach awaiting review", async ({ page }) => {
    await signIn(page, "operator");
    await page.goto("/#/jobs/new");
    await page.getByLabel("Choose a folder").setInputFiles(INBOX);
    await expect(page.getByText(/files?, .* in \d+ folder/)).toBeVisible();
    await page.getByRole("button", { name: "Upload and run" }).click();
    await expect(page).toHaveURL(/#\/jobs\/[^/]+$/);
    await expect(page.locator(".page-head .chip")).toHaveText("finished", { timeout: 150_000 });
    await expectNoPlanted(page);
    await shoot(page, "operator-job-progress");
    await page.goto("/#/review");
    await expect(page.locator("tbody tr")).toHaveCount(4);
    await expect(page.locator("tbody tr .chip", { hasText: "awaiting review" })).toHaveCount(4);
  });

  test("reviewer matches image IDs to the append rows, approves 3 and rejects 1", async ({ page }) => {
    await signIn(page, "reviewer");
    let rejected = 0;
    for (let i = 0; i < 4; i += 1) {
      await page.goto("/#/review");
      await expect(page.locator("tbody tr")).toHaveCount(4 - i);
      if (i === 0) await shoot(page, "reviewer-review-queue");
      const rid = (await page.locator("tbody tr a.mono").first().innerText()).trim();
      await page.getByRole("link", { name: rid }).click();
      await expect(page.getByRole("heading", { name: "What will be appended" })).toBeVisible();
      await expectImageIdsMatch(page);
      await expectNoPlanted(page);
      if (i === 0) await shoot(page, "reviewer-review-record");
      const autoQaFailed = await page.getByText("Auto-QA failed: this record can only be rejected").count();
      if (autoQaFailed || (i === 3 && rejected === 0)) {
        await reject(page);
        rejected += 1;
      } else {
        await approve(page);
      }
    }
    expect(rejected).toBe(1);
    await page.goto("/#/review");
    await expect(page.getByText("Nothing is waiting for review.")).toBeVisible();
  });

  test("records list shows 3 and the records CSV has 3 rows", async ({ page }) => {
    await signIn(page, "reviewer");
    await page.goto("/#/records");
    await expect(page.getByText("3 finalised records")).toBeVisible();
    await expectNoPlanted(page);
    const href = await page.locator("table.downloads tr", { hasText: "Records" }).getByRole("link").first().getAttribute("href");
    const csv = await (await page.request.get(href as string)).text();
    const lines = csv.trim().split(/\r?\n/);
    expect(lines).toHaveLength(4); // header + 3 rows
  });

  test("custodian governance actions", async ({ page }) => {
    await signIn(page, "custodian");
    await custodianActions(page);
  });

  test("auditor sees the review and governance events and a verified chain", async ({ page }) => {
    await signIn(page, "auditor");
    await page.goto("/#/audit");
    await expect(page.getByText(/Hash chain verified: \d+ events, no break\./)).toBeVisible();
    const actions = await page.locator("tbody tr td:nth-child(4)").allInnerTexts();
    for (const a of ["job.started", "job.finished", "record.approved", "record.finalised", "record.rejected",
      "licensee.changed", "reid.recorded", "list.imported", "breach.opened", "breach.ec_notified", "breach.closed",
      "release_config.changed"]) {
      expect(actions, a).toContain(a);
    }
    await expectNoPlanted(page);
  });
});

async function expectImageIdsMatch(page: Page) {
  const shown = (await page.getByTestId("image-id").allInnerTexts()).map((s) => s.trim()).sort();
  expect(shown.length).toBeGreaterThan(0);
  await page.getByRole("tab", { name: "Image JSON" }).click();
  const rows = await page.locator("#append-panel").innerText();
  const appended = [...rows.matchAll(/"image_id":"([^"]+)"/g)].map((m) => m[1]).sort();
  expect(appended).toEqual(shown);
}

async function approve(page: Page) {
  const form = page.locator("form.decision");
  for (const thumb of await page.locator(".image-strip li", { hasText: "not yet opened" }).all()) {
    await thumb.locator("button.thumb").click();
    await page.getByRole("button", { name: "Open full size" }).click();
  }
  for (const box of await form.locator("label.check input[type=checkbox]").all()) await box.check();
  const finding = form.getByLabel("Finding category");
  if (!(await finding.inputValue())) await finding.selectOption({ index: 1 });
  await form.getByLabel(/^Note/).fill("Checked; no identifiers seen.");
  await expect(form.getByRole("list", { name: "Still needed" })).toHaveCount(0);
  const url = page.url();
  await form.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page).not.toHaveURL(url);
}

async function reject(page: Page) {
  const form = page.locator("form.decision");
  await form.getByLabel("Reject (R)").check();
  await form.getByLabel("Reason").selectOption({ index: 1 });
  await form.getByLabel(/^Note/).fill("Rejected in the end-to-end walkthrough.");
  const url = page.url();
  await form.getByRole("button", { name: "Reject", exact: true }).click();
  await expect(page).not.toHaveURL(url);
}

async function custodianActions(page: Page) {
  await page.goto("/#/custodian/licensees");
  await page.getByLabel("ID (A–Z, 0–9, -)").fill("LIC-DEMO");
  await page.getByLabel("Legal name").fill("Demo Research Lab");
  await page.getByLabel("DAC approval ref").fill("DAC-2026-01");
  await page.getByLabel("DAC approval date").fill("2026-11-01");
  await page.getByRole("button", { name: "Save licensee" }).click();
  await expect(page.getByText("Licensee LIC-DEMO saved.")).toBeVisible();

  await page.goto("/#/custodian/reid");
  await page.getByLabel("Modality (e.g. CT)").fill("CT");
  await page.getByLabel("Tested on").fill("2026-11-28");
  await page.getByLabel("Tester").fill("External tester A");
  await page.getByLabel("Cases attempted").fill("50");
  await page.getByLabel("Method").fill("Linkage attempt");
  await page.getByRole("button", { name: "Record test" }).click();
  await expect(page.getByText(/Test #\d+ recorded: pass\./)).toBeVisible();

  await page.goto("/#/custodian/lists");
  await page.getByLabel("CSV file").setInputFiles({ name: "staff.csv", mimeType: "text/csv", buffer: Buffer.from("uhid\nDEMO-0000\n") });
  await page.getByRole("button", { name: "Import" }).click();
  await expect(page.getByText(/Staff \/ VIP list imported as version \d+/)).toBeVisible();
  await expect(page.locator("body")).not.toContainText("DEMO-0000");

  await page.goto("/#/custodian/breaches");
  await page.getByLabel("Discovered at").fill("2026-11-29T09:00");
  await page.getByLabel("What happened").fill("Walkthrough breach entry");
  await page.getByRole("button", { name: "Open breach" }).click();
  await page.getByRole("button", { name: "EC notified now" }).click();
  await expect(page.getByText(/EC notified/).first()).toBeVisible();
  await page.getByRole("button", { name: "Close breach" }).click();
  await expect(page.getByText(/Breach BR-\d+ closed\./)).toBeVisible();

  await page.goto("/#/custodian/ethics");
  await expect(page.getByRole("heading", { name: "Record an ethics approval" })).toBeVisible();
  await page.getByLabel("Smallest group size k").fill("6");
  await page.getByRole("button", { name: "Save release rules" }).click();
  await expect(page.getByText("Release rules saved.")).toBeVisible();
}
