# Plan 4a: the light/dark theme toggle — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A light/dark toggle on the admin dashboard and the login page. The first visit follows the
operating system, an explicit choice persists, nothing flashes on load, and every admin page is
legible in both themes.

**Architecture:** Tailwind already uses `darkMode: "class"` and almost every component carries
`dark:` styles; what is missing is anything that puts `dark` on `<html>`. A pure module decides the
theme, an inline `<head>` script applies it before the first paint, and a small client hook reads and
changes it. Charts and the lot plan read the hook, because their colours are props, not classes.

**Tech Stack:** Next.js 15 (app router), React 19, Tailwind 3.4, lucide-react, recharts, Node's
built-in test runner for pure modules.

**Spec:** `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §8 (and §10 item 4).

## Global Constraints

- Two themes only: `"light"` and `"dark"`. First visit: `prefers-color-scheme`. An explicit choice is
  stored in `localStorage` under the key `spl-theme` and wins thereafter.
- Every `localStorage` and `matchMedia` access is wrapped in try/catch. A blocked storage falls back to
  the system preference and never throws.
- The public board is unchanged. It stays dark through its own wrapper (`src/app/board/layout.tsx`),
  whatever the stored choice (doc `06` §8.2).
- Pure modules in `src/lib/` import nothing through the `@/` alias. `node --test` runs them directly
  and cannot resolve the alias (see `tests/review-badges.test.ts`).
- New UI copy is English, like the rest of the dashboard (spec §7.6).
- Frontend checks from a worktree need `npm ci` in `platform/frontend` first (worktrees have no
  `node_modules`).

## Review Focus

- **Blocked storage** (Safari private mode, cookies disabled): the page renders in the system theme,
  the toggle still switches the theme for the visit, and nothing throws. Tested in Task 1 (`vm` run
  with a throwing `localStorage`) and Task 2 (`setTheme` with a throwing `localStorage`).
- **The operating system switches theme while the page is open:** with no stored choice the page
  follows; with a stored choice it does not. Tested in Task 2.
- **The board after choosing light:** the board stays dark. Checked in Task 4's screenshots.
- **A reload in dark mode:** no light frame first. Checked in Task 4 by reloading with the cache
  disabled.
- **Charts in dark mode:** axis labels and tooltips are readable. Tested in Task 3 (contrast at least
  4.5:1 against the card) and checked in Task 4's screenshots.

---

### Task 1: The theme decision and the pre-paint script

**Files:**
- Create: `platform/frontend/src/lib/theme.ts`
- Test: `platform/frontend/tests/theme.test.ts`

**Interfaces:**
- Produces:
  - `export type Theme = "light" | "dark"`
  - `export const THEME_STORAGE_KEY = "spl-theme"`
  - `export function resolveTheme(stored: string | null, systemPrefersDark: boolean): Theme`: a
    stored `"light"` or `"dark"` wins; anything else (null, `""`, `"blue"`) gives the system's theme
  - `export function otherTheme(theme: Theme): Theme`
  - `export const THEME_INIT_SCRIPT: string`: self-contained ES5 that reads the key (try/catch), asks
    `window.matchMedia("(prefers-color-scheme: dark)")` (try/catch), and calls
    `document.documentElement.classList.toggle("dark", isDark)`. It must agree with `resolveTheme` for
    every input.

- [ ] **Step 1: Write the failing tests**

```ts
import assert from "node:assert/strict";
import { test } from "node:test";
import vm from "node:vm";

import { THEME_INIT_SCRIPT, THEME_STORAGE_KEY, otherTheme, resolveTheme } from "../src/lib/theme.ts";

test("a stored choice wins over the system", () => {
  assert.equal(resolveTheme("light", true), "light");
  assert.equal(resolveTheme("dark", false), "dark");
});

test("no usable stored choice follows the system", () => {
  for (const stored of [null, "", "blue", "Dark"]) {
    assert.equal(resolveTheme(stored, true), "dark");
    assert.equal(resolveTheme(stored, false), "light");
  }
});

test("otherTheme flips", () => {
  assert.equal(otherTheme("light"), "dark");
  assert.equal(otherTheme("dark"), "light");
});

/** Runs the inline script against stubs; returns whether <html> ended up dark. */
function runInitScript(opts: { stored: string | null; dark: boolean; storageThrows?: boolean; mediaThrows?: boolean }): boolean {
  const classes = new Set<string>();
  const context = {
    localStorage: {
      getItem: (key: string) => {
        if (opts.storageThrows) throw new Error("SecurityError");
        return key === THEME_STORAGE_KEY ? opts.stored : null;
      },
    },
    window: {
      matchMedia: (query: string) => {
        if (opts.mediaThrows) throw new Error("no matchMedia");
        return { matches: query === "(prefers-color-scheme: dark)" && opts.dark };
      },
    },
    document: {
      documentElement: {
        classList: { toggle: (name: string, on: boolean) => (on ? classes.add(name) : classes.delete(name)) },
      },
    },
  };
  vm.runInNewContext(THEME_INIT_SCRIPT, context);
  return classes.has("dark");
}

test("the inline script agrees with resolveTheme for every input", () => {
  for (const stored of [null, "light", "dark", "junk"]) {
    for (const dark of [true, false]) {
      assert.equal(runInitScript({ stored, dark }), resolveTheme(stored, dark) === "dark", `${stored}/${dark}`);
    }
  }
});

test("the inline script survives blocked storage and a missing matchMedia", () => {
  assert.equal(runInitScript({ stored: "light", dark: true, storageThrows: true }), true);
  assert.equal(runInitScript({ stored: null, dark: true, mediaThrows: true }), false);
});
```

- [ ] **Step 2: Run the tests and see them fail**

Run (from `platform/frontend`): `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test tests/theme.test.ts`
Expected: FAIL, cannot find module `../src/lib/theme.ts`.

- [ ] **Step 3: Implement `src/lib/theme.ts`**

`THEME_INIT_SCRIPT` is a plain string literal (no template interpolation of functions) that uses
`THEME_STORAGE_KEY`'s value. A missing `matchMedia` means "not dark".

- [ ] **Step 4: Run the tests and see them pass**

Run: `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test tests/theme.test.ts`
Expected: 5 tests pass.

- [ ] **Step 5: Commit**

```bash
git add platform/frontend/src/lib/theme.ts platform/frontend/tests/theme.test.ts
git commit -m "feat: the theme decision and the script that applies it before the first paint"
```

---

### Task 2: The hook, the toggle, and where it appears

**Files:**
- Create: `platform/frontend/src/lib/theme-store.ts` (pure apart from the DOM objects it is given; no `@/` imports)
- Create: `platform/frontend/src/components/theme-toggle.tsx`
- Modify: `platform/frontend/src/app/layout.tsx` (the `<head>` script)
- Modify: `platform/frontend/src/app/globals.css` (`color-scheme` per theme)
- Modify: `platform/frontend/src/components/providers.tsx` (follow the system while no choice is stored)
- Modify: `platform/frontend/src/app/admin/layout.tsx` (sidebar footer, mobile header, the "Checking session…" screen)
- Modify: `platform/frontend/src/app/login/page.tsx` (top-right corner)
- Test: `platform/frontend/tests/theme-store.test.ts`

**Interfaces:**
- Consumes: `Theme`, `THEME_STORAGE_KEY`, `resolveTheme`, `otherTheme` from Task 1.
- Produces:
  - `export interface ThemeEnv { root: { classList: { contains(n: string): boolean; toggle(n: string, on: boolean): unknown } }; storage: Pick<Storage, "getItem" | "setItem"> | null; prefersDark(): boolean }`
  - `export function currentTheme(env: ThemeEnv): Theme`, which reads the `dark` class
  - `export function setTheme(env: ThemeEnv, theme: Theme): void`, which toggles the class and stores the choice (a throwing `setItem` is swallowed)
  - `export function storedChoice(env: ThemeEnv): Theme | null` (a throwing `getItem` → `null`)
  - `export function followSystem(env: ThemeEnv, prefersDark: boolean): void`: when
    `storedChoice(env)` is null, it applies `resolveTheme(null, prefersDark)` without storing it;
    otherwise it does nothing
  - `export function browserThemeEnv(): ThemeEnv`, built from `document`, `window.localStorage` (null when access throws) and `matchMedia`
  - in `theme-toggle.tsx` (`"use client"`): `export function useTheme(): [Theme, (t: Theme) => void]`
    via `useSyncExternalStore`. It subscribes with a `MutationObserver` on `<html>`'s `class`, and the
    server snapshot is `"light"`. Also `export function ThemeToggle({ className }: { className?: string })`:
    a button showing lucide `Moon` in light and `Sun` in dark, with `aria-label` and `title`
    `"Switch to dark theme"` or `"Switch to light theme"`.

- [ ] **Step 1: Write the failing tests** (`tests/theme-store.test.ts`, with a fake `ThemeEnv` built from a `Set` and a `Map`)

```ts
test("setTheme toggles the class and stores the choice", () => {
  const env = fakeEnv({ dark: false });
  setTheme(env, "dark");
  assert.equal(currentTheme(env), "dark");
  assert.equal(env.store.get("spl-theme"), "dark");
});

test("setTheme still switches when storage throws", () => {
  const env = fakeEnv({ dark: false, storageThrows: true });
  setTheme(env, "dark");
  assert.equal(currentTheme(env), "dark");
});

test("storedChoice ignores junk and blocked storage", () => {
  assert.equal(storedChoice(fakeEnv({ stored: "junk" })), null);
  assert.equal(storedChoice(fakeEnv({ stored: "dark", storageThrows: true })), null);
  assert.equal(storedChoice(fakeEnv({ stored: "light" })), "light");
});

test("a system change is followed only while nothing is stored", () => {
  // followSystem(env, prefersDark) is what providers.tsx calls on a matchMedia change
  const free = fakeEnv({ stored: null, dark: false });
  followSystem(free, true);
  assert.equal(currentTheme(free), "dark");
  const chosen = fakeEnv({ stored: "light", dark: false });
  followSystem(chosen, true);
  assert.equal(currentTheme(chosen), "light");
});
```

`fakeEnv({ dark?, stored?, storageThrows? })` is a test helper that returns a `ThemeEnv` plus its
backing `store: Map<string, string>`.

- [ ] **Step 2: Run the tests and see them fail**

Run: `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test tests/theme-store.test.ts`
Expected: FAIL, the module is missing.

- [ ] **Step 3: Implement `src/lib/theme-store.ts`**, then `src/components/theme-toggle.tsx`

- [ ] **Step 4: Wire it in**
  - `layout.tsx`: inside `<html lang="vi" suppressHydrationWarning>`, add
    `<head><script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} /></head>`.
  - `globals.css`: replace `color-scheme: light dark;` with `:root { color-scheme: light; }` and
    `:root.dark { color-scheme: dark; }`.
  - `providers.tsx`: a `useEffect` subscribes to the `(prefers-color-scheme: dark)` media query's
    `change` event and calls `followSystem(browserThemeEnv(), event.matches)`. It cleans up on unmount
    and is wrapped in try/catch.
  - `admin/layout.tsx`: `<ThemeToggle />` beside the sign-out button in the sidebar footer, at the end
    of the mobile header, and in the top-right corner of the "Checking session…" screen.
  - `login/page.tsx`: `<ThemeToggle className="absolute right-4 top-4" />` (make the outer wrapper
    `relative`).

- [ ] **Step 5: Run the tests and the type check**

Run (from `platform/frontend`): `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"` and then `npx tsc --noEmit`
Expected: all node tests pass; `tsc` prints nothing.

- [ ] **Step 6: Commit**

```bash
git add platform/frontend/src platform/frontend/tests/theme-store.test.ts
git commit -m "feat: a theme toggle on the dashboard and the login page, following the system until chosen"
```

---

### Task 3: Theme-aware charts and lot plan

**Files:**
- Create: `platform/frontend/src/lib/chart-theme.ts`
- Modify: `platform/frontend/src/app/admin/analytics/page.tsx`, `platform/frontend/src/app/admin/comparison/page.tsx`, `platform/frontend/src/app/admin/devices/page.tsx` (every `CartesianGrid`, `XAxis`, `YAxis`, `Tooltip`, `Legend`)
- Modify: `platform/frontend/src/app/admin/page.tsx:313` (`<LotPlan … theme={theme} />`)
- Test: `platform/frontend/tests/chart-theme.test.ts`

**Interfaces:**
- Consumes: `Theme` (Task 1), `useTheme` (Task 2).
- Produces: `export interface ChartColors { grid: string; tick: string; tooltipBg: string; tooltipBorder: string; tooltipText: string }`
  and `export function chartColors(theme: Theme): ChartColors`. Values:

  | | light | dark |
  |---|---|---|
  | grid | `rgba(148,163,184,0.25)` | `rgba(148,163,184,0.18)` |
  | tick | `#475569` | `#CBD5E1` |
  | tooltipBg | `#FFFFFF` | `#0F172A` |
  | tooltipBorder | `#E2E8F0` | `#334155` |
  | tooltipText | `#0F172A` | `#F1F5F9` |

  Series colours (`#0EA5E9`, `#22C55E`, …) stay as they are.

- [ ] **Step 1: Write the failing test**

```ts
// WCAG relative-luminance contrast, written in the test so the test owns the definition.
function contrast(a: string, b: string): number { /* sRGB → linear → luminance → (L1+0.05)/(L2+0.05) */ }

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
```

- [ ] **Step 2: Run it and see it fail**

Run: `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test tests/chart-theme.test.ts`
Expected: FAIL, the module is missing.

- [ ] **Step 3: Implement `chartColors`, then apply it**

In each page: `const [theme] = useTheme(); const c = chartColors(theme);` Then
`<CartesianGrid stroke={c.grid} …/>`, `tick={{ fill: c.tick, fontSize: 11 }}` on the axes (keep the
existing `fontSize`), and `contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }}`
with `labelStyle={{ color: c.tooltipText }}` on every `Tooltip`. The admin overview's `LotPlan` gets
`theme={theme}`.

- [ ] **Step 4: Run the tests and the type check**

Run: `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"` and `npx tsc --noEmit`
Expected: all pass; `tsc` prints nothing.

- [ ] **Step 5: Commit**

```bash
git add platform/frontend/src platform/frontend/tests/chart-theme.test.ts
git commit -m "feat: charts and the lot plan follow the theme"
```

---

### Task 4: Both themes checked on every page

**Files:**
- Modify: whatever the audit finds. Expected candidates: `platform/frontend/src/components/ui.tsx`,
  `session-sheet.tsx`, `fee-policy-editor.tsx`, and the admin pages with the fewest `dark:` styles
  (analytics, sessions, comparison, vehicles, settings).

**Interfaces:** none new.

- [ ] **Step 1: Start a throwaway stack with data** (never the live `smartparkinglot` project)

The memory note on disposable compose projects applies:
- use `docker compose -p spl-ui-4a -f D:/<checkout>/platform/docker-compose.yml up -d db redis mosquitto backend`;
- take a throwaway `.env` from `.env.example` with generated values (`JWT_SECRET` of 32 or more
  characters) and `CORS_ORIGINS=http://localhost:3100`;
- set free host ports in the shell (`POSTGRES_PORT`, `MQTT_PORT`, `BACKEND_PORT`);
- then run `docker compose -p spl-ui-4a … exec backend python -m scripts.seed --days 30`.

Run the frontend with `NEXT_PUBLIC_API_URL=http://localhost:<BACKEND_PORT> npx next dev -p 3100`, and
sign in with the throwaway `.env`'s admin account.
Expected: `http://localhost:3100/admin` shows seeded data.

- [ ] **Step 2: Screenshot every page in both themes**

In the built-in browser, screenshot each page in light and in dark, at desktop width and at 375 px:
- the login page;
- `/admin` and its sub-pages: `sessions`, `review`, `vehicles`, `cards`, `zones`, `devices`,
  `analytics`, `comparison`, `settings`;
- one open session sheet;
- the board after choosing light.

Save them to the scratchpad. Expected: each one has readable text, visible borders, inputs that look
like inputs, and no white panel inside a dark page.

- [ ] **Step 3: Fix every gap found**, by adding the missing `dark:` classes next to the light ones,
  following the pairs already used in `ui.tsx` (`bg-white` ↔ `dark:bg-slate-900`, `border-slate-200` ↔
  `dark:border-slate-800`, `text-slate-900` ↔ `dark:text-slate-100`, `text-slate-500` ↔
  `dark:text-slate-400`). Re-screenshot the fixed pages.

- [ ] **Step 4: Check that nothing flashes and the choice persists**

With the cache disabled, choose dark and reload `/admin/analytics` three times. Then restore the
system default by removing `spl-theme` from local storage in DevTools, and reload again.
Expected: no light frame before the dark page; after removing the key, the page follows the system.

- [ ] **Step 5: Run the gates**

Run (from `platform/`): `.venv/Scripts/python.exe check.py --only frontend,build`
Expected: both gates `passed`.

- [ ] **Step 6: Tear down and commit**

Run `docker compose -p spl-ui-4a -f D:/<checkout>/platform/docker-compose.yml down -v --rmi local`,
delete the throwaway `.env`, then:

```bash
git add platform/frontend/src
git commit -m "fix: every admin page is legible in the dark theme"
```

Send the user the before and after screenshots of the pages that changed.
