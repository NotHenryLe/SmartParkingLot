import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // The board's palette is fixed by doc 06 section 8.2: near-black ground,
        // green for available, red for full, all at a contrast ratio of 7:1 or
        // better so the sign is readable from 15 m. Red and muted grey since spec
        // 2026-09-19: #EF4444 and #64748B gave only 3.8:1 and 4.1:1. The muted grey
        // is measured on a class panel (5% white over the ground), where the stale
        // count stands: #A1ADC0 is 7.7:1 there (#94A3B8 was only 6.8:1).
        board: {
          bg: "#0A0E14",
          free: "#22C55E",
          full: "#991B1B",
          muted: "#A1ADC0",
          panel: "#111827",
        },
        slot: {
          free: "#22C55E",
          occupied: "#EF4444",
          unknown: "#64748B",
          disagree: "#F59E0B",
        },
      },
      fontFamily: {
        sans: ["system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      fontSize: {
        // The free-slot count. Doc 06 section 8.2 requires at least 320 px.
        board: ["22rem", { lineHeight: "0.9", letterSpacing: "-0.04em" }],
      },
    },
  },
  plugins: [],
};

export default config;
