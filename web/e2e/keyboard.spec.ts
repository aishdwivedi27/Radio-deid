// Keyboard-only walkthrough (Phase 6 acceptance): sign in, move through the navigation, open a record and its
// images without a mouse; every focused control shows a visible focus ring. TR-ACC-01.
import { expect, test, type Page } from "@playwright/test";
import { PASSWORD, USERS } from "./helpers";

async function focusRing(page: Page): Promise<{ ok: boolean; where: string }> {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return { ok: false, where: "body" };
    const s = getComputedStyle(el);
    const ok = (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== "none";
    return { ok, where: `${el.outerHTML.slice(0, 100)} outline=${s.outlineStyle} ${s.outlineWidth}` };
  });
}

// Press Tab until the focused element matches, checking the focus ring on every stop.
async function tabTo(page: Page, matches: (el: { tag: string; text: string; label: string }) => boolean, max = 60) {
  const seen: string[] = [];
  for (let i = 0; i < max; i += 1) {
    await page.keyboard.press("Tab");
    const ring = await focusRing(page);
    seen.push(ring.where.slice(0, 60));
    // Past the last control, Tab leaves the page (browser toolbar) once and wraps to the top.
    if (ring.where === "body" && seen.at(-2) !== "body") continue;
    expect(ring.ok, `focus ring visible on ${ring.where}; before: ${seen.slice(-4, -1).join(" | ")}`).toBe(true);
    const el = await page.evaluate(() => {
      const a = document.activeElement as HTMLElement;
      return { tag: a.tagName.toLowerCase(), text: (a.textContent ?? "").trim(), label: a.getAttribute("aria-label") ?? (a as HTMLInputElement).labels?.[0]?.textContent?.trim() ?? "" };
    });
    if (matches(el)) return;
  }
  throw new Error("control not reached by Tab");
}

test("reviewer works the station with the keyboard only", async ({ page }) => {
  await page.goto("/#/");
  await expect(page.getByLabel("Username")).toBeVisible();
  await tabTo(page, (e) => e.label === "Username");
  await page.keyboard.type(USERS.reviewer);
  await tabTo(page, (e) => e.label === "Password");
  await page.keyboard.type(PASSWORD);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();

  await tabTo(page, (e) => e.tag === "a" && e.text === "Records");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Records", level: 1 })).toBeVisible();
  await expect(page.locator("tbody tr").first()).toBeVisible();
  await page.waitForLoadState("networkidle");

  await tabTo(page, (e) => e.tag === "a" && /^S[0-9A-F]{12}$/.test(e.text), 120);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#\/records\/S[0-9A-F]{12}$/);
  await tabTo(page, (e) => e.tag === "button" && /^S[0-9A-F]{12}-\d{4}-/.test(e.text), 120);
  await page.keyboard.press("Enter");
  await expect(page.locator(".image-large img")).toBeVisible();
});
