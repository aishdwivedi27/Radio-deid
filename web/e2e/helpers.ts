// Shared steps for the end-to-end tests: the seeded users and signing in through the real login screen.
import { expect, type Page } from "@playwright/test";
import path from "node:path";

// Synthetic demo login for the throwaway station, never a real credential.
export const PASSWORD = "Demo-Pass-2026!"; // pragma: allowlist secret
export const USERS = {
  admin: "admin1",
  custodian: "custodian1",
  operator: "operator1",
  reviewer: "reviewer1",
  auditor: "auditor1",
} as const;
export type Role = keyof typeof USERS;

// Names planted in the synthetic inbox (tests/fixtures/make_sample_data.py). None may ever reach a screen.
export const PLANTED = ["Iyer", "Lakshmi", "Ananya", "Ramesh", "Sharma", "Patel", "Sunrise Diagnostics", "MG Road", "Tech^Sunil"];

export async function signIn(page: Page, role: Role): Promise<void> {
  await page.context().clearCookies();
  await page.goto("/#/");
  await page.reload();
  await page.getByLabel("Username").fill(USERS[role]);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

// The page as the user sees it must carry no planted identifier.
export async function expectNoPlanted(page: Page): Promise<void> {
  const text = await page.locator("body").innerText();
  for (const name of PLANTED) expect(text, `planted "${name}" on ${page.url()}`).not.toContain(name);
}

const SHOTS = path.resolve(import.meta.dirname, "..", "..", "docs", "screenshots");
const SIZES = [{ width: 1440, height: 900 }, { width: 390, height: 844 }];

// Screenshot one screen at 1440 px and 390 px in light and dark (git-ignored docs/screenshots/, D-052), and
// check there is no horizontal page scroll at either width (Design rules).
export async function shoot(page: Page, name: string): Promise<void> {
  for (const size of SIZES) {
    await page.setViewportSize(size);
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      await page.waitForTimeout(150);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      const widest = overflow > 0 ? await page.evaluate(widestElement) : "";
      expect(overflow, `horizontal scroll on ${name} at ${size.width} px: ${widest}`).toBeLessThanOrEqual(0);
      await page.screenshot({ path: path.join(SHOTS, `${name}-${size.width}-${colorScheme}.png`), fullPage: true });
    }
  }
  await page.setViewportSize(SIZES[0]);
  await page.emulateMedia({ colorScheme: "light" });
}

// The deepest element that sticks out past the right edge of the page, to name the cause of a scroll.
function widestElement(): string {
  const limit = document.documentElement.clientWidth;
  let found = "";
  const clipped = (el: Element) => {
    for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
      if (["auto", "scroll", "hidden"].includes(getComputedStyle(a).overflowX)) return true;
    }
    return false;
  };
  for (const el of Array.from(document.querySelectorAll("body *"))) {
    if (el.getBoundingClientRect().right > limit + 1 && !clipped(el)) found = `${el.tagName.toLowerCase()}.${el.className} right=${Math.round(el.getBoundingClientRect().right)}`;
  }
  return found;
}
