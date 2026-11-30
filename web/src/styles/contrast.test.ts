// Contrast >= 4.5:1 (WCAG AA, Phase 6 design rules) for every text/background pair the CSS uses,
// in the light theme and in the dark theme. Tokens are read from theme.css itself. TR-ACC-01.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(__dirname, "theme.css"), "utf-8");

function tokens(block: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of block.matchAll(/--([a-z-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)) out[m[1]] = m[2].toLowerCase();
  return out;
}

const darkStart = css.indexOf("@media (prefers-color-scheme: dark)");
const light = tokens(css.slice(0, darkStart));
const dark = { ...light, ...tokens(css.slice(darkStart)) };

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const lin = (c: number) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

export function ratio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// [foreground, background]
const PAIRS: [string, string][] = [
  ["text", "bg"], ["text", "surface"], ["text", "fill"], ["heading", "bg"], ["heading", "fill"],
  ["muted", "bg"], ["muted", "surface"], ["muted", "fill"], ["accent", "bg"], ["accent", "surface"],
  ["accent-text", "accent"], ["header-text", "header"], ["header-muted", "header"],
  ["ok-fg", "ok-bg"], ["warn-fg", "warn-bg"], ["bad-fg", "bad-bg"], ["info-fg", "info-bg"],
  ["bad-fg", "surface"], ["ok-fg", "surface"], ["warn-fg", "surface"],
];

describe.each([
  ["light", light],
  ["dark", dark],
])("%s theme contrast", (_name, theme) => {
  it.each(PAIRS)("%s on %s is at least 4.5:1", (fg, bg) => {
    expect(theme[fg], `missing token --${fg}`).toBeDefined();
    expect(theme[bg], `missing token --${bg}`).toBeDefined();
    expect(ratio(theme[fg], theme[bg])).toBeGreaterThanOrEqual(4.5);
  });
});

describe("palette", () => {
  it("uses the prescribed light tokens", () => {
    expect(light.header).toBe("#1c2b3a");
    expect(light.text).toBe("#334155");
    expect(light.border).toBe("#cbd5e1");
    expect(light.fill).toBe("#eef2f6");
  });
});
