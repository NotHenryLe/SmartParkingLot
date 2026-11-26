// Recharts takes colours as props, not Tailwind classes, so the charts read them from here.
import type { Theme } from "./theme.ts";

export interface ChartColors {
  grid: string;
  tick: string;
  tooltipBg: string;
  tooltipBorder: string;
  tooltipText: string;
  /** Outline of a bar drawn in the colour it stands for, so a white bar on the light card
   * and a black one on the dark card still show; ColorSwatch's border pair in ui.tsx. */
  swatchOutline: string;
  /** The band behind a hovered bar; recharts 2.x paints it opaque #ccc when given no fill. */
  cursor: string;
}

const LIGHT: ChartColors = {
  grid: "rgba(148,163,184,0.25)",
  tick: "#475569",
  tooltipBg: "#FFFFFF",
  tooltipBorder: "#E2E8F0",
  tooltipText: "#0F172A",
  swatchOutline: "#CBD5E1",
  cursor: "rgba(148,163,184,0.2)",
};

const DARK: ChartColors = {
  grid: "rgba(148,163,184,0.18)",
  tick: "#CBD5E1",
  tooltipBg: "#0F172A",
  tooltipBorder: "#334155",
  tooltipText: "#F1F5F9",
  swatchOutline: "#475569",
  cursor: "rgba(148,163,184,0.12)",
};

export function chartColors(theme: Theme): ChartColors {
  return theme === "dark" ? DARK : LIGHT;
}

export interface TooltipOptions {
  /** A BarChart: its hover cursor is a filled band, so it gets the themed fill. Line and area
   * charts keep recharts' thin stroke cursor. */
  bar?: boolean;
  /** Item rows in the text colour, for bars coloured per <Cell>, whose rows would otherwise
   * fall back to black. Elsewhere the rows keep their series colour. */
  textItems?: boolean;
}

export interface ThemedTooltipProps {
  contentStyle: { background: string; borderColor: string; color: string };
  labelStyle: { color: string };
  itemStyle?: { color: string };
  cursor?: { fill: string };
}

/** The themed props every recharts <Tooltip> takes: spread them, then add the chart's own. */
export function tooltipProps(c: ChartColors, options: TooltipOptions = {}): ThemedTooltipProps {
  return {
    contentStyle: { background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText },
    labelStyle: { color: c.tooltipText },
    ...(options.textItems ? { itemStyle: { color: c.tooltipText } } : {}),
    ...(options.bar ? { cursor: { fill: c.cursor } } : {}),
  };
}
