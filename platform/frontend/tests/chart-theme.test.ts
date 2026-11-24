import assert from "node:assert/strict";
import { test } from "node:test";

import { chartColors } from "../src/lib/chart-theme.ts";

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

test("tooltip text is readable on the tooltip in both themes", () => {
  for (const t of ["light", "dark"] as const) {
    const c = chartColors(t);
    assert.ok(contrast(c.tooltipText, c.tooltipBg) >= 4.5, t);
  }
});
