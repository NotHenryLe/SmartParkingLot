import assert from "node:assert/strict";
import { test } from "node:test";

import { chartColors, tooltipProps } from "../src/lib/chart-theme.ts";

// WCAG relative-luminance contrast, written here so the test owns the definition.
function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

test("axis labels are readable on the card in both themes", () => {
  assert.ok(contrast(chartColors("light").tick, "#FFFFFF") >= 4.5);
  assert.ok(contrast(chartColors("dark").tick, "#0F172A") >= 4.5);
});

test("a colour bar that matches its card keeps an outline at least as visible as the card's border", () => {
  // White on the light card, black on the dark one: the hexes GET /api/v1/stats/distribution?dim=color
  // sends (backend/app/api/v1/stats.py), and the cards' bg-white / dark:bg-slate-900 with their
  // border-slate-200 / dark:border-slate-800.
  const cases = [
    { theme: "light", card: "#FFFFFF", border: "#E2E8F0", bar: "#F8FAFC" },
    { theme: "dark", card: "#0F172A", border: "#1E293B", bar: "#111827" },
  ] as const;
  for (const { theme, card, border, bar } of cases) {
    const outline = chartColors(theme).swatchOutline;
    assert.ok(contrast(outline, card) >= contrast(border, card), `${theme}: outline vs card`);
    assert.ok(contrast(outline, bar) >= contrast(border, card), `${theme}: outline vs bar`);
  }
});

test("tooltip text is readable on the tooltip in both themes", () => {
  for (const t of ["light", "dark"] as const) {
    const c = chartColors(t);
    assert.ok(contrast(c.tooltipText, c.tooltipBg) >= 4.5, t);
  }
});

// recharts 2.x draws a BarChart's hover cursor as an opaque #ccc band unless it is given a fill.
test("the bar hover cursor is a faint slate band in both themes", () => {
  assert.equal(chartColors("light").cursor, "rgba(148,163,184,0.2)");
  assert.equal(chartColors("dark").cursor, "rgba(148,163,184,0.12)");
});

test("tooltipProps carries the themed tooltip styles, and the cursor only for bar charts", () => {
  for (const t of ["light", "dark"] as const) {
    const c = chartColors(t);
    const plain = tooltipProps(c);
    assert.deepEqual(
      plain.contentStyle,
      { background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText },
      t,
    );
    assert.deepEqual(plain.labelStyle, { color: c.tooltipText }, t);
    // Line and area charts keep recharts' thin stroke cursor; item rows keep their series colour.
    assert.equal("cursor" in plain, false, t);
    assert.equal("itemStyle" in plain, false, t);
    const bar = tooltipProps(c, { bar: true });
    assert.deepEqual(bar.cursor, { fill: c.cursor }, t);
    assert.deepEqual(bar.contentStyle, plain.contentStyle, t);
    assert.deepEqual(tooltipProps(c, { textItems: true }).itemStyle, { color: c.tooltipText }, t);
  }
});
