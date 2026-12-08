// The local OHIF viewer in a real browser (D-071, D-073): "Open in DICOM viewer" on a record opens a new tab
// on the viewer port and the image is drawn. Skipped when OHIF is not vendored (CI builds without it).
import { expect, test } from "@playwright/test";
import { existsSync } from "node:fs";
import path from "node:path";
import { signIn } from "./helpers";

const ohif = path.resolve(import.meta.dirname, "..", "..", "vendor", "ohif", "index.html");

test("Open in DICOM viewer opens the record in OHIF in a new tab", async ({ page, context }) => {
  test.skip(!existsSync(ohif), "OHIF not vendored");
  await signIn(page, "reviewer");
  await page.goto("/#/records");
  await page.getByRole("link", { name: /^S[0-9A-F]{12}$/ }).first().click();
  await expect(page).toHaveURL(/#\/records\/S[0-9A-F]{12}$/);
  const [tab] = await Promise.all([
    context.waitForEvent("page"),
    page.getByRole("button", { name: "Open in DICOM viewer" }).click(),
  ]);
  const errors: string[] = [];
  tab.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await tab.waitForURL(/127\.0\.0\.1:8800\/viewer\/dicomjson/, { timeout: 20_000 });
  await expect(tab.locator("canvas").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("status")).toContainText("Opened in the DICOM viewer");
  expect(errors).toEqual([]);
});
