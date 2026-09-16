"use client";

/**
 * The public availability board - doc 06 section 8, FR-9; layout A of spec
 * 2026-09-15 section 4.3.
 *
 * This screen has different constraints from everything else in the system: it
 * is read at 15 m, it runs unattended for days, and nobody is standing next to
 * it to notice when it is wrong. So the rules it follows are unusual:
 *
 *   - UNKNOWN slots are subtracted from the free count, never counted as free.
 *     A board that invites a driver into a space it cannot see is worse than a
 *     board that admits it does not know.
 *   - FULL requires knowing a class is full: no free bay AND no unknown one,
 *     on fresh data. "No free slots" and "no idea" must never render the same.
 *   - The freshness stamp is always visible, and past 30 s the numbers and the
 *     plan desaturate and a chip appears. Never show a confident number over
 *     stale data.
 *   - Nothing is focusable, nothing scrolls, the cursor is hidden, and the page
 *     reloads itself every 6 h so a long-lived leak cannot accumulate.
 *   - Dark only. It does not inherit the admin theme switcher.
 *
 * Layout A: one large counter per vehicle class on the left, readable across
 * the plaza; the lot plan on the right, which says where to go. The plan is
 * static geometry fetched once; slot states arrive with the counts.
 */

import { useEffect, useMemo, useRef, useState } from "react";

import { LotPlan } from "@/components/lot-plan";
import { useAvailability, useClock, useLotPlan } from "@/lib/live";
import { ageSeconds } from "@/lib/format";
import type { AvailabilityClass, SlotState, VehicleClass } from "@/lib/types";

const STALE_AFTER_S = 30;
const RELOAD_AFTER_MS = 6 * 60 * 60 * 1000;
const CLASSES: VehicleClass[] = ["motorbike", "car"];
const CLASS_LABEL: Record<VehicleClass, string> = { motorbike: "XE MÁY", car: "Ô TÔ" };

/** Animates a count over 400 ms. The only moving thing on the page. */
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

function ClassCounter({
  vehicleClass,
  counts,
  stale,
  hasData,
}: {
  vehicleClass: VehicleClass;
  counts: AvailabilityClass | undefined;
  stale: boolean;
  hasData: boolean;
}) {
  const free = counts?.free ?? 0;
  const total = counts?.total ?? 0;
  const unknown = counts?.unknown ?? 0;
  const animated = useAnimatedNumber(free);
  // Every bay of this class is UNKNOWN: the platform cannot see it at all.
  const blind = total > 0 && unknown === total;
  const full = hasData && total > 0 && free === 0 && unknown === 0 && !stale;
  const colour = full ? "#FFFFFF" : stale || blind ? "#64748B" : "#22C55E";

  return (
    <div
      className="flex flex-1 flex-col justify-center rounded-2xl px-4 py-3 transition-colors duration-500 md:px-[2vw]"
      style={{ backgroundColor: full ? "#EF4444" : "rgba(255,255,255,0.05)" }}
    >
      <p className="text-[13px] font-semibold uppercase tracking-[0.18em] text-white/80 md:text-[clamp(18px,2vmax,40px)]">
        {CLASS_LABEL[vehicleClass]} · {full ? "HẾT CHỖ" : blind ? "CHƯA XÁC ĐỊNH" : "CÒN TRỐNG"}
      </p>
      <div className="flex items-baseline gap-2 md:gap-[1vw]">
        <span
          className="text-[clamp(64px,17vh,320px)] font-bold leading-none tabular-nums transition-colors duration-500"
          style={{ color: colour }}
        >
          {!hasData || blind ? "—" : animated}
        </span>
        <span className="text-[clamp(24px,4vmax,80px)] font-semibold tabular-nums text-white/45">
          / {total || "—"}
        </span>
      </div>
    </div>
  );
}

export default function BoardPage() {
  const { data } = useAvailability();
  const plan = useLotPlan();
  const clock = useClock(1000);

  // Self-reload, so a board left running for a week is a fresh page each morning.
  useEffect(() => {
    const timer = setTimeout(() => window.location.reload(), RELOAD_AFTER_MS);
    return () => clearTimeout(timer);
  }, []);

  const age = data ? ageSeconds(data.updated_at) : Number.POSITIVE_INFINITY;
  const stale = !data || data.stale || age > STALE_AFTER_S;
  const unknown = data?.unknown ?? 0;
  const total = data?.total ?? 0;
  // Every slot is UNKNOWN: distinct from stale, which means the platform itself
  // stopped answering - here it answers promptly and the answer is "I do not know".
  const blind = total > 0 && unknown === total;
  const degraded = stale || blind;

  const states = useMemo(
    () =>
      Object.fromEntries((data?.slots ?? []).map((slot) => [slot.code, slot.state])) as Record<
        string,
        SlotState
      >,
    [data],
  );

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

  return (
    <main
      className={[
        "flex min-h-screen flex-col select-none font-sans antialiased",
        // The kiosk layout is fixed and unscrollable; the phone layout is an
        // ordinary document that may scroll.
        "md:fixed md:inset-0 md:min-h-0 md:overflow-hidden md:cursor-none",
      ].join(" ")}
      style={{ backgroundColor: "#0A0E14" }}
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

      {/* counters and plan - 85 % on the board, stacked on a phone */}
      <section className="flex flex-1 flex-col gap-3 px-4 py-3 md:h-[85%] md:flex-none md:flex-row md:gap-[2vw] md:px-[3vw] md:py-[1.5vh]">
        <div className="flex flex-col gap-3 md:w-[34%] md:gap-[2vh]">
          {CLASSES.map((vehicleClass) => (
            <ClassCounter
              key={vehicleClass}
              vehicleClass={vehicleClass}
              counts={(data?.classes ?? []).find((c) => c.vehicle_class === vehicleClass)}
              stale={stale}
              hasData={Boolean(data)}
            />
          ))}
          {unknown > 0 && !blind && (
            <p className="text-center text-[13px] text-amber-400/90 md:text-[clamp(16px,1.6vmax,30px)]">
              +{unknown} chưa xác định · unconfirmed
            </p>
          )}
        </div>
        <div
          className={[
            "min-h-[45vh] flex-1 transition duration-500 md:min-h-0",
            degraded ? "opacity-40 grayscale" : "",
          ].join(" ")}
        >
          {plan && <LotPlan plan={plan} states={states} theme="dark" className="h-full w-full" />}
        </div>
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
