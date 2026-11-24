/**
 * The theme store: the `dark` class on <html> and the stored choice.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  currentTheme,
  followSystem,
  reapplyTheme,
  setTheme,
  storedChoice,
  type ThemeEnv,
} from "../src/lib/theme-store.ts";

function fakeEnv(
  opts: { dark?: boolean; stored?: string | null; storageThrows?: boolean; systemDark?: boolean } = {},
) {
  const classes = new Set<string>(opts.dark ? ["dark"] : []);
  const store = new Map<string, string>();
  if (opts.stored != null) store.set("spl-theme", opts.stored);
  const writes: string[] = [];
  const env: ThemeEnv & { store: Map<string, string>; writes: string[] } = {
    root: {
      classList: {
        contains: (n) => classes.has(n),
        toggle: (n, on) => {
          if (on) classes.add(n);
          else classes.delete(n);
        },
      },
    },
    storage: {
      getItem: (k) => {
        if (opts.storageThrows) throw new Error("blocked");
        return store.get(k) ?? null;
      },
      setItem: (k, v) => {
        writes.push(k);
        if (opts.storageThrows) throw new Error("blocked");
        store.set(k, v);
      },
    },
    prefersDark: () => opts.systemDark ?? false,
    store,
    writes,
  };
  return env;
}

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
  const free = fakeEnv({ stored: null, dark: false });
  followSystem(free, true);
  assert.equal(currentTheme(free), "dark");
  assert.equal(free.store.has("spl-theme"), false);
  const chosen = fakeEnv({ stored: "light", dark: false });
  followSystem(chosen, true);
  assert.equal(currentTheme(chosen), "light");
});

// A recovered hydration mismatch re-renders <html> and drops the class the init script set;
// reapplyTheme puts back what the init script decided, from storage or the system.
test("reapplyTheme restores a stored dark choice whose class was dropped", () => {
  const env = fakeEnv({ stored: "dark", dark: false, systemDark: false });
  reapplyTheme(env);
  assert.equal(currentTheme(env), "dark");
});

test("reapplyTheme follows a dark system when nothing is stored", () => {
  const env = fakeEnv({ stored: null, dark: false, systemDark: true });
  reapplyTheme(env);
  assert.equal(currentTheme(env), "dark");
});

test("reapplyTheme keeps a stored light choice over a stray class and a dark system", () => {
  const env = fakeEnv({ stored: "light", dark: true, systemDark: true });
  reapplyTheme(env);
  assert.equal(currentTheme(env), "light");
});

test("reapplyTheme falls back to the system theme when storage throws", () => {
  const dark = fakeEnv({ stored: "light", storageThrows: true, dark: false, systemDark: true });
  reapplyTheme(dark);
  assert.equal(currentTheme(dark), "dark");
  const light = fakeEnv({ stored: "dark", storageThrows: true, dark: true, systemDark: false });
  reapplyTheme(light);
  assert.equal(currentTheme(light), "light");
});

test("reapplyTheme never writes storage", () => {
  for (const stored of ["dark", "light", null]) {
    for (const systemDark of [true, false]) {
      const env = fakeEnv({ stored, dark: false, systemDark });
      reapplyTheme(env);
      assert.deepEqual(env.writes, [], `stored ${stored}, system dark ${systemDark}`);
    }
  }
});

test("a missing storage is tolerated", () => {
  const env = fakeEnv();
  env.storage = null;
  setTheme(env, "dark");
  assert.equal(currentTheme(env), "dark");
  assert.equal(storedChoice(env), null);
});
