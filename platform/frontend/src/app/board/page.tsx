"use client";

/**
 * The public availability board - doc 06 section 8, FR-9.
 *
 * This screen has different constraints from everything else in the system: it
 * is read at 15 m, it runs unattended for days, and nobody is standing next to
 * it to notice when it is wrong. So the rules it follows are unusual:
 *
 *   - UNKNOWN slots are subtracted from the free count, never counted as free.
 *     A board that invites a driver into a space it cannot see is worse than a
 *     board that admits it does not know.
 *   - FULL requires knowing the lot is full. "No free slots" and "no idea" are
 *     different states and must never render the same.
 *   - The freshness stamp is always visible, and past 30 s the number
 *     desaturates and a chip appears. Never show a confident number over stale
 *     data.
 *   - Nothing is focusable, nothing scrolls, the cursor is hidden, and the page
 *     reloads itself every 6 h so a long-lived leak cannot accumulate.
 *   - Dark only. It does not inherit the admin theme switcher.
 *
 * Two layouts, one route (section 8.3): the fixed percentage-height kiosk
 * layout from md upward, and a stacked, scrollable one below it for the
 * driver's phone reached by QR code. Type is sized in vmax so the 1080x1920
 * portrait board is not a shrunken copy of the landscape one, and the free
 * count in vh because FR-9.2 states its requirement as a fraction of viewport
 * height.
 */

import { useEffect, useMemo, useRef, useState } from "react";

import { useAvailability, useClock } from "@/lib/live";
import { ageSeconds } from "@/lib/format";

const STALE_AFTER_S = 30;
const RELOAD_AFTER_MS = 6 * 60 * 60 * 1000;

/** Animates the count over 400 ms. The only moving thing on the page. */
function useAnimatedNumber(target: number, durationMs = 400): number {
  const [value, setValue] = useState(target);
  const fromRef = useRef(target);
  const frameRef = useRef<number>(0);

  useEffect(() => {
    const from = fromRef.current;
    if (from === target) return;
    const started = performance.now();

    const step = (nowMs: number) => {
      const progress = Math.min(1, (nowMs - started) / durationMs);
      // Ease-out: the number arrives gently instead of snapping, which reads as
      // deliberate rather than glitchy from across a car park.
      const eased = 1 - (1 - progress) ** 3;
      setValue(Math.round(from + (target - from) * eased));
      if (progress < 1) frameRef.current = requestAnimationFrame(step);
      else fromRef.current = target;
    };

    frameRef.current = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frameRef.current);
  }, [target, durationMs]);

  return value;
}

export default function BoardPage() {
  const { data } = useAvailability();
  const clock = useClock(1000);

  // Self-reload, so a board left running for a week is a fresh page each morning.
  useEffect(() => {
    const timer = setTimeout(() => window.location.reload(), RELOAD_AFTER_MS);
    return () => clearTimeout(timer);
  }, []);

  const age = data ? ageSeconds(data.updated_at) : Number.POSITIVE_INFINITY;
  const stale = !data || data.stale || age > STALE_AFTER_S;
  const free = data?.free ?? 0;
  const unknown = data?.unknown ?? 0;
  const total = data?.total ?? 0;
  const animated = useAnimatedNumber(free);

  // Every slot is UNKNOWN: the platform can see nothing at all. Distinct from
  // stale, which means the platform itself stopped answering - here it answers
  // promptly and the answer is "I do not know".
  const blind = total > 0 && unknown === total;
  const degraded = stale || blind;

  // FULL requires knowing the lot is full, not merely counting no free slots.
  // Without the unknown check, every node dying renders a confident red BÃI ĐẦY
  // over a lot that might be empty - the exact failure doc 06 rule 3 exists to
  // prevent.
  const full = Boolean(data) && free === 0 && unknown === 0 && !stale;

  const clockText = useMemo(
    () =>
      new Intl.DateTimeFormat("vi-VN", {
        timeZone: "Asia/Ho_Chi_Minh",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      }).format(clock),
    [clock],
  );

  const numberColour = full ? "#FFFFFF" : degraded ? "#64748B" : "#22C55E";

  return (
    <main
      className={[
        "flex min-h-screen flex-col select-none font-sans antialiased",
        "transition-colors duration-500",
        // The kiosk layout is fixed and unscrollable; the phone layout is an
        // ordinary document that may scroll.
        "md:fixed md:inset-0 md:min-h-0 md:overflow-hidden md:cursor-none",
      ].join(" ")}
      style={{ backgroundColor: full ? "#EF4444" : "#0A0E14" }}
      aria-live="polite"
      data-kiosk="true"
    >
      {/* header - 8 % on the board, auto on a phone */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-x-3 px-4 py-2 md:h-[8%] md:min-h-[56px] md:flex-nowrap md:px-[3vw] md:py-0">
        <h1 className="text-[15px] font-bold leading-tight tracking-wide text-white md:text-[clamp(20px,2.4vmax,44px)]">
          BÃI ĐỖ XE THÔNG MINH
          <span className="ml-2 font-normal text-white/60">· SMART PARKING</span>
        </h1>
        <time className="font-mono text-[15px] tabular-nums text-white/80 md:text-[clamp(20px,2.2vmax,40px)]">
          {clockText}
        </time>
      </header>

      {/* the number - 45 % on the board */}
      <section className="flex shrink-0 flex-col items-center justify-center py-4 md:h-[45%] md:py-0">
        <p
          className={[
            "text-center text-[13px] font-semibold uppercase tracking-[0.2em]",
            "md:text-[clamp(24px,2.6vmax,48px)]",
            full || degraded ? "text-white" : "text-white/70",
          ].join(" ")}
        >
          {full
            ? "BÃI ĐẦY · FULL"
            : blind
              ? "CHƯA XÁC ĐỊNH · UNAVAILABLE"
              : "CÒN TRỐNG · AVAILABLE"}
        </p>
        <div className="flex items-baseline justify-center gap-2 md:gap-[2vw]">
          <span
            className="text-[clamp(120px,33vh,600px)] font-bold leading-none tabular-nums transition-colors duration-500"
            style={{ color: numberColour }}
          >
            {!data || blind ? "—" : animated}
          </span>
          <span className="text-[clamp(28px,6vmax,110px)] font-semibold tabular-nums text-white/45">
            / {total || "—"}
          </span>
        </div>
        {unknown > 0 && !blind && (
          <p className="mt-1 text-center text-[13px] text-amber-400/90 md:mt-[1vh] md:text-[clamp(18px,1.8vmax,34px)]">
            +{unknown} chưa xác định · unconfirmed
          </p>
        )}
      </section>

      {/* zones - 15 % on the board, stacked on a phone */}
      <section className="flex shrink-0 flex-col gap-2 px-4 md:h-[15%] md:flex-row md:items-stretch md:gap-[2vw] md:px-[3vw]">
        {(data?.zones ?? []).map((zone) => {
          const ratio = zone.total ? zone.free / zone.total : 0;
          return (
            <div
              key={zone.id}
              className="flex flex-1 flex-col justify-center rounded-2xl bg-white/5 px-3 py-2 md:px-[2vw] md:py-0"
            >
              <div className="flex items-baseline justify-between">
                <span className="text-[15px] font-semibold text-white/90 md:text-[clamp(20px,2vmax,38px)]">
                  {zone.name}
                </span>
                <span className="text-[15px] font-bold tabular-nums text-white md:text-[clamp(22px,2.2vmax,42px)]">
                  {zone.free}
                  <span className="text-white/50">/{zone.total}</span>
                </span>
              </div>
              <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-white/10 md:mt-[1vh] md:h-[1.6vh] md:min-h-[10px]">
                <div
                  className="h-full rounded-full transition-[width] duration-500"
                  style={{
                    width: `${Math.round(ratio * 100)}%`,
                    backgroundColor: degraded ? "#64748B" : "#22C55E",
                  }}
                />
              </div>
            </div>
          );
        })}
      </section>

      {/* slot map - 25 % on the board */}
      <section className="flex flex-1 flex-wrap content-center items-center justify-center gap-1.5 px-4 py-3 md:h-[25%] md:flex-none md:gap-[1vw] md:px-[3vw] md:py-0">
        {(data?.slots ?? []).map((slot) => (
          <div
            key={slot.code}
            className="flex min-w-[52px] flex-col items-center rounded-xl px-2 py-1 md:min-w-[7vw] md:px-[1.2vw] md:py-[0.8vh]"
            style={{
              backgroundColor:
                slot.state === "free"
                  ? "rgba(34,197,94,0.16)"
                  : slot.state === "occupied"
                    ? "rgba(239,68,68,0.16)"
                    : "rgba(100,116,139,0.16)",
              // The hatch makes UNKNOWN legible as "no information" rather than
              // as a third colour that a viewer has to decode.
              backgroundImage:
                slot.state === "unknown"
                  ? "repeating-linear-gradient(45deg, rgba(148,163,184,0.25) 0 6px, transparent 6px 12px)"
                  : undefined,
            }}
          >
            <span className="text-[13px] font-bold text-white/85 md:text-[clamp(18px,1.75vmax,34px)]">
              {slot.code}
            </span>
            <span
              className="text-[14px] leading-none md:text-[clamp(20px,1.9vmax,36px)]"
              style={{
                color:
                  slot.state === "free"
                    ? "#22C55E"
                    : slot.state === "occupied"
                      ? "#EF4444"
                      : "#94A3B8",
              }}
            >
              {slot.state === "free" ? "▢" : slot.state === "occupied" ? "▉" : "▨"}
            </span>
          </div>
        ))}
      </section>

      {/* footer - 7 % on the board */}
      <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 px-4 py-2 md:h-[7%] md:min-h-[40px] md:flex-nowrap md:px-[3vw] md:py-0">
        <span
          className={[
            "text-[12px] md:text-[clamp(15px,1.9vmax,36px)]",
            degraded ? "text-board-muted" : "text-white/55",
          ].join(" ")}
        >
          Cập nhật · updated{" "}
          {Number.isFinite(age) ? `${Math.max(0, Math.round(age))} s` : "—"} ago
        </span>
        {degraded && (
          <span className="rounded-full bg-amber-500/20 px-2.5 py-1 text-[12px] font-semibold text-amber-300 md:px-[1.5vw] md:py-[0.6vh] md:text-[clamp(15px,1.8vmax,34px)]">
            {stale ? "ĐANG CẬP NHẬT · UPDATING" : "MẤT CẢM BIẾN · SENSORS OFFLINE"}
          </span>
        )}
      </footer>
    </main>
  );
}
