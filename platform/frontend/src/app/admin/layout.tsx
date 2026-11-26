"use client";

/**
 * The authenticated dashboard shell.
 *
 * Doc 06 section 7 calls this route group "(admin)". A plain `admin/` segment is
 * used instead because every route inside it genuinely lives under /admin - a
 * route group would hide the prefix and then it would have to be written back
 * into each page. Same layout, same URLs, one less indirection.
 */

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  Car,
  ClipboardCheck,
  Cpu,
  CreditCard,
  GitCompare,
  LayoutDashboard,
  LogOut,
  MapPinned,
  ScanLine,
  Settings,
} from "lucide-react";

import { api, can, tokens, type SessionUser } from "@/lib/api";
import { ThemeToggle } from "@/components/theme-toggle";
import { Badge } from "@/components/ui";

const NAV = [
  { href: "/admin", label: "Live overview", icon: LayoutDashboard },
  { href: "/admin/sessions", label: "Sessions", icon: Activity },
  { href: "/admin/review", label: "Review queue", icon: ClipboardCheck },
  { href: "/admin/recognition", label: "Recognition", icon: ScanLine },
  { href: "/admin/vehicles", label: "Vehicles", icon: Car },
  { href: "/admin/cards", label: "Cards", icon: CreditCard },
  { href: "/admin/zones", label: "Zones & calibration", icon: MapPinned },
  { href: "/admin/devices", label: "Devices", icon: Cpu },
  { href: "/admin/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/admin/comparison", label: "Comparison study", icon: GitCompare },
  { href: "/admin/settings", label: "Settings", icon: Settings },
];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<SessionUser | null>(null);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    const stored = tokens.user();
    if (!stored || !tokens.access()) {
      router.replace("/login");
      return;
    }
    setUser(stored);
    setChecked(true);
  }, [router]);

  const logout = async () => {
    try {
      await api.post("/api/v1/auth/logout");
    } catch {
      // A failed logout call still means this browser should forget its tokens.
    }
    tokens.clear();
    router.replace("/login");
  };

  if (!checked) {
    return (
      <div className="relative flex min-h-screen items-center justify-center text-sm text-slate-500 dark:text-slate-400">
        <ThemeToggle className="absolute right-4 top-4" />
        Checking session…
      </div>
    );
  }

  return (
    <div className="flex min-h-screen bg-slate-50 dark:bg-slate-950">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200 bg-white lg:flex dark:border-slate-800 dark:bg-slate-900">
        <div className="px-4 py-5">
          <p className="text-sm font-bold text-slate-900 dark:text-slate-100">
            Smart Parking Lot
          </p>
          <p className="text-xs text-slate-500 dark:text-slate-400">HCMUT pilot</p>
        </div>
        <nav className="flex-1 space-y-0.5 px-2">
          {NAV.map(({ href, label, icon: Icon }) => {
            const active = href === "/admin" ? pathname === href : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                className={[
                  "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition",
                  active
                    ? "bg-sky-50 font-medium text-sky-700 dark:bg-sky-950/50 dark:text-sky-300"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
                ].join(" ")}
              >
                <Icon className="h-4 w-4" />
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="border-t border-slate-200 px-3 py-3 dark:border-slate-800">
          <Link
            href="/board"
            target="_blank"
            className="mb-2 block rounded-lg px-3 py-2 text-xs text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          >
            Open public board ↗
          </Link>
          <div className="flex items-center justify-between px-3 py-1">
            <div>
              <p className="text-sm font-medium text-slate-800 dark:text-slate-100">
                {user?.username}
              </p>
              <Badge tone={can(user?.role, "admin") ? "violet" : can(user?.role, "operator") ? "sky" : "slate"}>
                {user?.role}
              </Badge>
            </div>
            <div className="flex items-center">
              <ThemeToggle />
              <button
                onClick={logout}
                title="Sign out"
                className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-4 py-2 lg:hidden dark:border-slate-800 dark:bg-slate-900">
          {/* Only the links scroll, so the toggle stays on screen at any width. */}
          <nav className="flex min-w-0 flex-1 items-center gap-3 overflow-x-auto">
            {NAV.map(({ href, label }) => (
              <Link
                key={href}
                href={href}
                className="whitespace-nowrap text-xs text-slate-600 dark:text-slate-300"
              >
                {label}
              </Link>
            ))}
          </nav>
          <ThemeToggle className="shrink-0" />
        </header>
        <main className="min-w-0 flex-1 p-4 lg:p-6">{children}</main>
      </div>
    </div>
  );
}
