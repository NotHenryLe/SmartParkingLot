// The light/dark decision. Pure: no imports, so node --test runs it directly.

export type Theme = "light" | "dark";

export const THEME_STORAGE_KEY = "spl-theme";

/** A stored "light" or "dark" wins; anything else follows the system. */
export function resolveTheme(stored: string | null, systemPrefersDark: boolean): Theme {
  if (stored === "light" || stored === "dark") return stored;
  return systemPrefersDark ? "dark" : "light";
}

export function otherTheme(theme: Theme): Theme {
  return theme === "dark" ? "light" : "dark";
}

/**
 * Inline ES5 for <head>: sets `dark` on <html> before the first paint, so a
 * dark user never sees a light flash. Mirrors resolveTheme; blocked storage or a
 * missing matchMedia degrade to the system preference / light and never throw.
 */
export const THEME_INIT_SCRIPT =
  "(function(){" +
  "var stored=null;" +
  "try{stored=localStorage.getItem('" + THEME_STORAGE_KEY + "');}catch(e){}" +
  "var dark=false;" +
  "try{dark=window.matchMedia('(prefers-color-scheme: dark)').matches;}catch(e){}" +
  "var isDark=stored==='dark'||(stored!=='light'&&dark);" +
  "document.documentElement.classList.toggle('dark',isDark);" +
  "})();";
