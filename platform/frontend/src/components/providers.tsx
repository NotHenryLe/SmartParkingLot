"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useLayoutEffect, useState } from "react";

import { browserThemeEnv, followSystem, reapplyTheme } from "@/lib/theme-store";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            // Live data arrives over the WebSocket, so polling would mostly
            // duplicate it. These defaults keep refetching for the pages that
            // are query-driven without making the socket redundant.
            staleTime: 15_000,
            refetchOnWindowFocus: false,
            retry: 1,
          },
        },
      }),
  );
  // A recovered hydration mismatch re-renders <html> and drops the `dark` class the init script
  // set, so the stored-or-system theme is applied again once mounted. A layout effect runs before
  // the browser paints that render, so no light frame shows in between.
  useLayoutEffect(() => {
    try {
      reapplyTheme(browserThemeEnv());
    } catch {
      // No DOM to reach: the page keeps the theme it has.
    }
  }, []);
  // While no theme choice is stored, the page follows the system's setting.
  useEffect(() => {
    try {
      const query = window.matchMedia("(prefers-color-scheme: dark)");
      const onChange = (event: MediaQueryListEvent) =>
        followSystem(browserThemeEnv(), event.matches);
      query.addEventListener("change", onChange);
      return () => query.removeEventListener("change", onChange);
    } catch {
      // No matchMedia: the page keeps the theme the init script chose.
    }
  }, []);
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
