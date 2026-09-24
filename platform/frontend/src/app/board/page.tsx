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
 *     A full class turns its own counter red; when every class is full, the
 *     whole screen turns red (doc 06 section 8.2).
 *   - The freshness stamp is always visible, and past 30 s the numbers and the
 *     plan desaturate and a chip appears. Never show a confident number over
 *     stale data.
 *   - Nothing is focusable, nothing scrolls, the cursor is hidden, and the page
 *     reloads itself every 6 h so a long-lived leak cannot accumulate.
 *   - Dark only. It does not inherit the admin theme switcher.
 *
 * Layout A: one large counter per vehicle class, readable across the plaza,
 * beside the lot plan on a landscape screen and above it on a portrait one;
 * the plan says where to go. The plan is static geometry fetched once; slot
 * states arrive with the counts.
 *
 * The kiosk layout (md and up) is sized in vmin, so the 1080x1920 portrait
 * board gets the same counters as the 1920x1080 landscape one, and any other
 * screen gets a proportional copy of one of the two. At both kiosk resolutions
 * each count is 30vmin = 324 px, meeting FR-9.2's 320 px, and no text is
 * below 32 px (doc 06 section 8.2). Below md, a phone gets a stacked,
 * scrollable layout with smaller type.
 */

import { useEffect, useMemo, useRef, useState } from "react";

import { LotPlan } from "@/components/lot-plan";
import { useAvailability, useClock, useLotPlan } from "@/lib/live";
import { ageSeconds } from "@/lib/format";
import type { AvailabilityClass, SlotState, VehicleClass } from "@/lib/types";

const STALE_AFTER_S = 30;
const RELOAD_AFTER_MS = 6 * 60 * 60 * 1000;
const CLASSES: VehicleClass[] = ["motorbike", "car"];
/** Bilingual: Vietnamese first, English second, one line each (doc 06 section 8.2). */
const CLASS_NAME: Record<VehicleClass, { vi: string; en: string }> = {
  motorbike: { vi: "XE MÁY", en: "MOTORBIKES" },
  car: { vi: "Ô TÔ", en: "CARS" },
};
const STATUS = {
  available: { vi: "CÒN TRỐNG", en: "AVAILABLE" },
  full: { vi: "HẾT CHỖ", en: "FULL" },
  blind: { vi: "CHƯA XÁC ĐỊNH", en: "UNAVAILABLE" },
} as const;
/**
 * The plan's labels at 2.4 times their /admin size. That keeps the smallest
 * label, a gate's, above 32 px on both kiosk screens: about 35 px at
 * 1920x1080, where the zone labels under the rows now make the plan's height
 * limit its scale, and about 33 px at 1080x1920, where its width does (spec
 * 2026-09-19 section 4). The sizes are measured, not derived: re-measure both
 * screens after changing this, with the script in Task 6 Step 9 of
 * docs/superpowers/plans/2026-09-23-lot-plan-redesign-2c2.md.
 */
const PLAN_LABEL_SCALE = 2.4;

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

interface ClassView {
  vehicleClass: VehicleClass;
  /** Undefined when the payload has no counts for this class. */
  counts: AvailabilityClass | undefined;
  /** Every bay of this class is UNKNOWN: the platform cannot see it at all. */
  blind: boolean;
  /** Known to be full: no free bay AND no unknown one, on fresh data. */
  full: boolean;
}

function classView(
  vehicleClass: VehicleClass,
  counts: AvailabilityClass | undefined,
  stale: boolean,
): ClassView {
  const total = counts?.total ?? 0;
  return {
    vehicleClass,
    counts,
    blind: total > 0 && counts?.unknown === total,
    full: !stale && total > 0 && counts?.free === 0 && counts?.unknown === 0,
  };
}

function ClassCounter({ view, stale }: { view: ClassView; stale: boolean }) {
  const { vehicleClass, counts, blind, full } = view;
  const animated = useAnimatedNumber(counts?.free ?? 0);
  const status = STATUS[full ? "full" : blind ? "blind" : "available"];
  // A class the payload has no counts for (a frontend deployed ahead of its
  // backend, say) reads "—" in grey, never a confident green 0.
  const colour = full ? "#FFFFFF" : !counts || stale || blind ? "#A1ADC0" : "#22C55E";
  const label = [
    "col-span-2 text-[13px] font-semibold uppercase tracking-[0.18em]",
    "md:whitespace-nowrap md:text-[3.2vmin] md:leading-[1.2] md:tracking-[0.06em]",
    "md:portrait:col-span-1 md:portrait:col-start-2 md:portrait:whitespace-normal",
  ].join(" ");

  // The labels above the count and its total on a phone and a landscape board.
  // On a portrait board the count stands left of the labels and the total, so
  // the two counters leave the plan as much height as they can. Its column is
  // at least two digits wide (1.15 em of the 30vmin count) and the count sits
  // right-aligned in it, so both counters' labels start at the same x.
  return (
    <div
      className={[
        "grid flex-1 grid-cols-[auto_1fr] content-center items-baseline gap-x-2 rounded-2xl px-4 py-3",
        "transition-colors duration-500",
        "md:gap-x-[1.5vmin] md:px-[2vmin] md:py-[1vmin]",
        "md:portrait:grid-cols-[minmax(34.5vmin,auto)_1fr] md:portrait:grid-rows-[auto_auto_1fr]",
        "md:portrait:items-start md:portrait:gap-x-[2vmin]",
      ].join(" ")}
      style={{ backgroundColor: full ? "#991B1B" : "rgba(255,255,255,0.05)" }}
    >
      <p className={`${label} md:portrait:row-start-1 ${full ? "text-white" : "text-white/85"}`}>
        {CLASS_NAME[vehicleClass].vi} · {status.vi}
      </p>
      <p className={`${label} md:portrait:row-start-2 ${full ? "text-white" : "text-white/70"}`}>
        {CLASS_NAME[vehicleClass].en} · {status.en}
      </p>
      <span
        className={[
          "text-[clamp(64px,17vh,320px)] font-bold leading-none tabular-nums transition-colors duration-500",
          "md:text-[30vmin] md:leading-[0.9]",
          "md:portrait:col-start-1 md:portrait:row-span-3 md:portrait:row-start-1",
          "md:portrait:self-center md:portrait:justify-self-end",
        ].join(" ")}
        style={{ color: colour }}
      >
        {!counts || blind ? "—" : animated}
      </span>
      <span
        className={[
          "text-[clamp(24px,4vmax,80px)] font-semibold tabular-nums",
          // 70% white is 9.6:1 on the ground; on the FULL red only full white
          // reaches 7:1 (doc 06 section 8.2).
          full ? "text-white" : "text-white/70",
          "md:text-[7vmin] md:leading-none",
          "md:portrait:col-start-2 md:portrait:row-start-3 md:portrait:self-end",
        ].join(" ")}
      >
        / {counts?.total || "—"}
      </span>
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

  const views = CLASSES.map((vehicleClass) =>
    classView(
      vehicleClass,
      (data?.classes ?? []).find((c) => c.vehicle_class === vehicleClass),
      stale,
    ),
  );
  // Doc 06 section 8.2's whole-screen FULL, for the lot as a whole: only when
  // every class is known to be full.
  const lotFull = views.every((view) => view.full);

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
        "transition-colors duration-500",
        // The kiosk layout is fixed and unscrollable; the phone layout is an
        // ordinary document that may scroll.
        "md:fixed md:inset-0 md:min-h-0 md:overflow-hidden md:cursor-none",
      ].join(" ")}
      style={{ backgroundColor: lotFull ? "#991B1B" : "#0A0E14" }}
      aria-live="polite"
      data-kiosk="true"
    >
      {/* header - 8 % on the board, auto on a phone */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-x-3 px-4 py-2 md:h-[8%] md:min-h-[56px] md:flex-nowrap md:px-[3vw] md:py-0">
        <h1 className="text-[15px] font-bold leading-tight tracking-wide text-white md:text-[clamp(20px,2.4vmax,44px)]">
          {/* Each half keeps its phrase; the <wbr /> is the one place the title may wrap, so on a portrait board "· SMART PARKING" moves down whole. */}
          <span className="whitespace-nowrap">BÃI ĐỖ XE THÔNG MINH</span>
          <wbr />
          <span className={`ml-2 whitespace-nowrap font-normal ${lotFull ? "text-white" : "text-white/60"}`}>· SMART PARKING</span>
        </h1>
        <time className={`font-mono text-[15px] tabular-nums md:text-[clamp(20px,2.2vmax,40px)] ${lotFull ? "text-white" : "text-white/80"}`}>
          {clockText}
        </time>
      </header>

      {/* counters and plan - 85 % on the board: side by side on a landscape
          screen, counters above the plan on a portrait one, stacked on a phone */}
      <section className="flex flex-1 flex-col gap-3 px-4 py-3 md:h-[85%] md:flex-none md:gap-[2vmin] md:px-[3vw] md:py-[1vmin] md:landscape:flex-row">
        {/* At least 56vmin wide on a landscape board, and wider rather than
            overflowing if a font sets the count or a label wider. */}
        <div className="flex flex-col gap-3 md:flex-none md:gap-[1vmin] md:landscape:w-max md:landscape:min-w-[56vmin]">
          {views.map((view) => (
            <ClassCounter key={view.vehicleClass} view={view} stale={stale} />
          ))}
          <p
            className={[
              "text-center text-[13px] text-amber-400/90",
              "md:whitespace-nowrap md:text-[3.2vmin] md:leading-[1.2]",
              // The board keeps this line's space when there is nothing to
              // say, so the counters do not jump as unknown bays come and go.
              unknown > 0 && !blind ? "" : "hidden md:invisible md:block",
            ].join(" ")}
          >
            +{unknown} chưa xác định · unconfirmed
          </p>
        </div>
        <div
          className={[
            "min-h-[45vh] min-w-0 flex-1 transition duration-500 md:min-h-0",
            degraded ? "opacity-40 grayscale" : "",
          ].join(" ")}
        >
          {plan && (
            <LotPlan
              plan={plan}
              states={states}
              theme="dark"
              labelScale={PLAN_LABEL_SCALE}
              className="h-full w-full"
            />
          )}
        </div>
      </section>

      {/* footer - 7 % on the board */}
      <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 px-4 py-2 md:h-[7%] md:min-h-[40px] md:flex-nowrap md:px-[3vw] md:py-0">
        <span
          className={[
            "text-[12px] md:text-[clamp(15px,1.9vmax,36px)]",
            degraded ? "text-board-muted" : lotFull ? "text-white" : "text-white/70",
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
