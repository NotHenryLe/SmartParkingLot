/**
 * The theme store: the `dark` class on <html> and the stored choice.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { currentTheme, followSystem, setTheme, storedChoice, type ThemeEnv } from "../src/lib/theme-store.ts";

function fakeEnv(opts: { dark?: boolean; stored?: string | null; storageThrows?: boolean } = {}) {
  const classes = new Set<string>(opts.dark ? ["dark"] : []);
  const store = new Map<string, string>();
  if (opts.stored != null) store.set("spl-theme", opts.stored);
  const env: ThemeEnv & { store: Map<string, string> } = {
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
        if (opts.storageThrows) throw new Error("blocked");
        store.set(k, v);
      },
    },
    prefersDark: () => false,
    store,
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

test("a missing storage is tolerated", () => {
  const env = fakeEnv();
  env.storage = null;
  setTheme(env, "dark");
  assert.equal(currentTheme(env), "dark");
  assert.equal(storedChoice(env), null);
});
