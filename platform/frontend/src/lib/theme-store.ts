// The theme's side effects, kept apart from the React hook so node --test can
// run them against a fake environment. The DOM objects arrive as arguments.

import { THEME_STORAGE_KEY, resolveTheme, type Theme } from "./theme.ts";

export interface ThemeEnv {
  root: { classList: { contains(n: string): boolean; toggle(n: string, on: boolean): unknown } };
  storage: Pick<Storage, "getItem" | "setItem"> | null;
  prefersDark(): boolean;
}

/** The theme on screen, read from the `dark` class the init script set. */
export function currentTheme(env: ThemeEnv): Theme {
  return env.root.classList.contains("dark") ? "dark" : "light";
}

/** An explicit "light" or "dark" in storage; junk or blocked storage is no choice. */
export function storedChoice(env: ThemeEnv): Theme | null {
  try {
    const value = env.storage?.getItem(THEME_STORAGE_KEY) ?? null;
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null;
  }
}

/** Apply a theme and remember it. A storage that refuses only loses the memory. */
export function setTheme(env: ThemeEnv, theme: Theme): void {
  env.root.classList.toggle("dark", theme === "dark");
  try {
    env.storage?.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Blocked storage: the switch still holds for this page view.
  }
}

/** While no choice is stored the page follows the system; nothing is stored here. */
export function followSystem(env: ThemeEnv, prefersDark: boolean): void {
  if (storedChoice(env) !== null) return;
  env.root.classList.toggle("dark", resolveTheme(null, prefersDark) === "dark");
}

/**
 * Put the init script's decision back on <html>: the stored choice, else the system's. Storage is
 * only read. Run once mounted, because a recovered hydration mismatch makes React re-render <html>
 * and reset the attributes it does not own, which drops the `dark` class the init script set.
 */
export function reapplyTheme(env: ThemeEnv): void {
  env.root.classList.toggle("dark", resolveTheme(storedChoice(env), env.prefersDark()) === "dark");
}

export function browserThemeEnv(): ThemeEnv {
  let storage: Storage | null = null;
  try {
    storage = window.localStorage;
  } catch {
    storage = null;
  }
  return {
    root: document.documentElement,
    storage,
    prefersDark: () => {
      try {
        return window.matchMedia("(prefers-color-scheme: dark)").matches;
      } catch {
        return false;
      }
    },
  };
}
