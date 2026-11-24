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
}

const LIGHT: ChartColors = {
  grid: "rgba(148,163,184,0.25)",
  tick: "#475569",
  tooltipBg: "#FFFFFF",
  tooltipBorder: "#E2E8F0",
  tooltipText: "#0F172A",
  swatchOutline: "#CBD5E1",
};

const DARK: ChartColors = {
  grid: "rgba(148,163,184,0.18)",
  tick: "#CBD5E1",
  tooltipBg: "#0F172A",
  tooltipBorder: "#334155",
  tooltipText: "#F1F5F9",
  swatchOutline: "#475569",
};

export function chartColors(theme: Theme): ChartColors {
  return theme === "dark" ? DARK : LIGHT;
}
