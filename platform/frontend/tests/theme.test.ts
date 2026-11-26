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
