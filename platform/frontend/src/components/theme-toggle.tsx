"use client";

import { Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

import { otherTheme, type Theme } from "@/lib/theme";
import { browserThemeEnv, currentTheme, setTheme } from "@/lib/theme-store";

function subscribe(onChange: () => void): () => void {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => observer.disconnect();
}

/** The theme on screen. The server and the first client render say "light". */
export function useTheme(): [Theme, (t: Theme) => void] {
  const theme = useSyncExternalStore(
    subscribe,
    () => currentTheme(browserThemeEnv()),
    () => "light" as Theme,
  );
  return [theme, (next) => setTheme(browserThemeEnv(), next)];
}

export function ThemeToggle({ className }: { className?: string }) {
  const [theme, set] = useTheme();
  const label = theme === "dark" ? "Switch to light theme" : "Switch to dark theme";
  return (
    <button
      type="button"
      onClick={() => set(otherTheme(theme))}
      aria-label={label}
      title={label}
      className={[
        "rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800",
        className ?? "",
      ].join(" ")}
    >
      {/* CSS picks the icon from the `dark` class the init script set, so it is right from the
          first paint; the store-driven label catches up at hydration. */}
      <Moon className="h-4 w-4 dark:hidden" aria-hidden />
      <Sun className="hidden h-4 w-4 dark:block" aria-hidden />
    </button>
  );
}
