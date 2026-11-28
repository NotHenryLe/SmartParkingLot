"use client";

/**
 * Live overview - doc 06 section 7.1.
 *
 * The segmented Camera | Ultrasonic | Both control is the one piece of UI the
 * build guide singles out: in "Both", a slot whose two sources disagree is
 * outlined in amber, which turns the comparison study from a chapter in a report
 * into something visible on a wall.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { api, can, qs, tokens } from "@/lib/api";
import { coalesce } from "@/lib/coalesce";
import { nodeStatus, type NodeStatus } from "@/lib/node-status";
import { useAdminEvents, useAvailability } from "@/lib/live";
import { ageSeconds, fmtAge, fmtDateTime, fmtDong, fmtTime, labelise } from "@/lib/format";
import {
  Badge,
  Button,
  Card,
  ColorSwatch,
  ErrorNote,
  Kpi,
  Sheet,
  Spinner,
  StateDot,
} from "@/components/ui";
import { HELD_QUERY_KEY, HeldVehicles, isHeldEvent } from "@/components/held-vehicles";
import { LotPlan } from "@/components/lot-plan";
import { useTheme } from "@/components/theme-toggle";
import { holdReasonLabel, heldFor } from "@/lib/recognition";
import type { ExitHoldReason } from "@/lib/recognition-types";
import type {
  Alert,
  GateStatus,
  LiveEvent,
  LotMap,
  Node,
  Slot,
  SlotHistoryPoint,
  SlotState,
  StatsSummary,
  VehicleClass,
} from "@/lib/types";

type SourceView = "camera" | "ultrasonic" | "both";

function shownState(slot: Slot, view: SourceView): SlotState {
  if (view === "camera") return slot.camera_state ?? "unknown";
  if (view === "ultrasonic") return slot.ultrasonic_state ?? "unknown";
  return slot.state;
}

/**
 * Sensor, node and gate events arrive over a hundred times a minute, and each
 * would refetch the whole lot map. They are coalesced into one refetch a second
 * (spec 2026-09-19 section 5.2, 2a follow-up M6).
 */
const LIVE_EVENT_TYPES = new Set(["slot_state", "node_health", "gate_status"]);
const LIVE_QUERY_KEYS = ["slots", "lot-map", "nodes", "gates"] as const;
const LIVE_REFETCH_MS = 1000;

/** A node dot's colours. GET /api/v1/nodes leaves retired nodes out, and a
 * node never seen is grey, not red (spec 2026-10-01 section 4). */
const NODE_CHIP: Record<NodeStatus, { chip: string; dot: string }> = {
  online: {
    chip: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300",
    dot: "bg-emerald-500",
  },
  offline: {
    chip: "bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300",
    dot: "bg-rose-500",
  },
  not_seen: {
    chip: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
    dot: "bg-slate-400",
  },
  retired: {
    chip: "bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400",
    dot: "bg-slate-300",
  },
};

export default function OverviewPage() {
  const queryClient = useQueryClient();
  const [theme] = useTheme();
  const { data: availability } = useAvailability();
  const [view, setView] = useState<SourceView>("both");
  const [selected, setSelected] = useState<Slot | null>(null);
  const [ticker, setTicker] = useState<LiveEvent[]>([]);
  const user = tokens.user();

  // Held in state, not a memo: React may discard a memo, and this object holds a timer.
  // queryClient is stable for the page's life, so the one instance serves it throughout.
  const [liveRefetch] = useState(() =>
    coalesce(() => {
      for (const key of LIVE_QUERY_KEYS) void queryClient.invalidateQueries({ queryKey: [key] });
    }, LIVE_REFETCH_MS),
  );
  useEffect(() => () => liveRefetch.cancel(), [liveRefetch]);

  const onEvent = useCallback(
    (event: LiveEvent) => {
      if (LIVE_EVENT_TYPES.has(event.type)) liveRefetch.trigger();
      if (event.type.startsWith("session_") || event.type === "gate_reject") {
        void queryClient.invalidateQueries({ queryKey: ["summary"] });
        setTicker((current) => [event, ...current].slice(0, 20));
      }
      if (isHeldEvent(event.type)) void queryClient.invalidateQueries({ queryKey: HELD_QUERY_KEY });
      if (event.type === "alert") {
        void queryClient.invalidateQueries({ queryKey: ["alerts"] });
        setTicker((current) => [event, ...current].slice(0, 20));
      }
    },
    [queryClient, liveRefetch],
  );
  const connection = useAdminEvents(onEvent);

  const lotMap = useQuery({
    queryKey: ["lot-map"],
    queryFn: ({ signal }) => api.get<LotMap>("/api/v1/lot-map", signal),
    refetchInterval: 15_000,
  });
  const nodes = useQuery({
    queryKey: ["nodes"],
    queryFn: ({ signal }) => api.get<Node[]>("/api/v1/nodes", signal),
    refetchInterval: 20_000,
  });
  const gates = useQuery({
    queryKey: ["gates"],
    queryFn: ({ signal }) => api.get<GateStatus[]>("/api/v1/gates", signal),
    refetchInterval: 20_000,
  });
  const alerts = useQuery({
    queryKey: ["alerts"],
    queryFn: () => api.get<{ items: Alert[] }>("/api/v1/alerts?unacknowledged_only=true"),
    refetchInterval: 30_000,
  });
  const summary = useQuery({
    queryKey: ["summary"],
    queryFn: () => api.get<StatsSummary>("/api/v1/stats/summary"),
    refetchInterval: 30_000,
  });
  const revenue = summary.data?.revenue_today;

  const counts = useMemo(() => {
    const list = lotMap.data?.slots ?? [];
    const tally = {
      total: list.length,
      free: 0,
      occupied: 0,
      unknown: 0,
      disagree: 0,
      byClass: {
        motorbike: { total: 0, free: 0 },
        car: { total: 0, free: 0 },
      } as Record<VehicleClass, { total: number; free: number }>,
    };
    for (const slot of list) {
      const state = shownState(slot, view);
      if (state === "free") tally.free += 1;
      else if (state === "occupied") tally.occupied += 1;
      else tally.unknown += 1;
      if (slot.disagree) tally.disagree += 1;
      tally.byClass[slot.accepts].total += 1;
      if (state === "free") tally.byClass[slot.accepts].free += 1;
    }
    return tally;
  }, [lotMap.data, view]);

  // What the plan draws, per the Camera | Ultrasonic | Both control.
  const plan = useMemo(() => {
    const list = lotMap.data?.slots ?? [];
    return {
      states: Object.fromEntries(list.map((slot) => [slot.code, shownState(slot, view)])) as Record<
        string,
        SlotState
      >,
      disagreeing: new Set(list.filter((slot) => slot.disagree).map((slot) => slot.code)),
      byCode: new Map(list.map((slot) => [slot.code, slot])),
      unplaced: list.filter((slot) => !slot.map_polygon),
    };
  }, [lotMap.data, view]);

  const occupancyPct = counts.total ? (100 * counts.occupied) / counts.total : 0;
  const age = availability ? ageSeconds(availability.updated_at) : Infinity;

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Live overview</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Updated {fmtAge(age)} ago ·{" "}
            <span
              className={
                connection === "open"
                  ? "text-emerald-600 dark:text-emerald-400"
                  : "text-amber-600 dark:text-amber-400"
              }
            >
              {connection === "open" ? "live" : "polling fallback"}
            </span>
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-slate-300 p-0.5 dark:border-slate-700">
          {(["camera", "ultrasonic", "both"] as SourceView[]).map((option) => (
            <button
              key={option}
              onClick={() => setView(option)}
              className={[
                "rounded-md px-3 py-1.5 text-sm capitalize transition",
                view === option
                  ? "bg-sky-600 text-white"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
              ].join(" ")}
            >
              {option}
            </button>
          ))}
        </div>
      </header>

      {(alerts.data?.items?.length ?? 0) > 0 && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 dark:border-amber-800 dark:bg-amber-950/30">
          <p className="mb-1 text-sm font-semibold text-amber-800 dark:text-amber-300">
            {alerts.data!.items.length} unacknowledged alert
            {alerts.data!.items.length === 1 ? "" : "s"}
          </p>
          <ul className="space-y-0.5">
            {alerts.data!.items.slice(0, 4).map((alert) => (
              <li key={alert.id} className="flex items-center gap-2 text-xs text-amber-900 dark:text-amber-200">
                <Badge tone={alert.severity === "critical" ? "red" : "amber"}>{alert.kind}</Badge>
                <span>{alert.message}</span>
                {alert.entity === "card" && alert.entity_id && (
                  <Link
                    href={`/admin/cards?q=${encodeURIComponent(alert.entity_id)}`}
                    className="underline"
                  >
                    View card
                  </Link>
                )}
                <span className="text-amber-700/70 dark:text-amber-300/70">{fmtTime(alert.ts)}</span>
                {can(user?.role, "operator") && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      await api.post(`/api/v1/alerts/${alert.id}/ack`);
                      void alerts.refetch();
                    }}
                  >
                    Acknowledge
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      <HeldVehicles />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-10">
        <Kpi label="Total slots" value={counts.total} />
        <Kpi label="Free" value={counts.free} tone="green" />
        <Kpi
          label="Motorbike free"
          value={`${counts.byClass.motorbike.free}/${counts.byClass.motorbike.total}`}
          tone="green"
        />
        <Kpi
          label="Car free"
          value={`${counts.byClass.car.free}/${counts.byClass.car.total}`}
          tone="green"
        />
        <Kpi label="Occupied" value={counts.occupied} tone="red" />
        <Kpi
          label="Unknown"
          value={counts.unknown}
          tone="amber"
          hint={counts.unknown ? "Not counted as free" : undefined}
        />
        <Kpi label="Occupancy" value={`${occupancyPct.toFixed(0)} %`} tone="sky" />
        <Kpi
          label="Vehicles inside"
          value={summary.data?.vehicles_inside ?? "—"}
          hint={`${summary.data?.entries_today ?? 0} entries today`}
        />
        {/* Two columns wide: a day's takings in dong do not fit one. */}
        <div className="col-span-2">
          <Kpi
            label="Revenue today"
            value={revenue ? fmtDong(revenue.motorbike + revenue.car) : "—"}
            hint={revenue ? `Motorbike ${fmtDong(revenue.motorbike)} · Car ${fmtDong(revenue.car)}` : undefined}
          />
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card
          className="xl:col-span-2"
          title="Lot plan"
          action={
            view === "both" && counts.disagree > 0 ? (
              <Badge tone="amber">{counts.disagree} source disagreement(s)</Badge>
            ) : null
          }
        >
          {lotMap.isLoading ? (
            <Spinner />
          ) : lotMap.error ? (
            <ErrorNote error={lotMap.error} />
          ) : lotMap.data ? (
            <div className="space-y-3">
              <LotPlan
                plan={lotMap.data}
                states={plan.states}
                theme={theme}
                highlight={view === "both" ? plan.disagreeing : undefined}
                onSelect={(code) => setSelected(plan.byCode.get(code) ?? null)}
                className="w-full rounded-lg"
              />
              {plan.unplaced.length > 0 && (
                <div>
                  <p className="mb-1.5 text-xs text-slate-500 dark:text-slate-400">
                    Not on the plan yet (no map polygon). Set a plan position on the Zones page.
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {plan.unplaced.map((slot) => (
                      <button
                        key={slot.id}
                        onClick={() => setSelected(slot)}
                        className="flex items-center gap-1.5 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm dark:border-slate-700"
                      >
                        <StateDot state={shownState(slot, view)} />
                        {slot.code}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : null}
        </Card>

        <div className="space-y-4">
          <Card title="Gates">
            {(gates.data ?? []).length === 0 ? (
              <p className="text-sm text-slate-500 dark:text-slate-400">No gate has reported status yet.</p>
            ) : (
              <ul className="space-y-2">
                {(gates.data ?? []).map((gate) => (
                  <li
                    key={gate.gate_id}
                    className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 dark:border-slate-800"
                  >
                    <div>
                      <p className="text-sm font-medium text-slate-800 dark:text-slate-100">
                        {gate.gate_id}
                      </p>
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        barrier {gate.barrier ?? "unknown"} · {fmtTime(gate.updated_at)}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Badge tone={gate.online ? "green" : "red"}>
                        {gate.online ? "online" : "offline"}
                      </Badge>
                      {/* FR-8.10: a viewer never sees these controls, and the
                          API refuses them regardless. */}
                      {can(user?.role, "operator") && (
                        <>
                          <Button
                            size="sm"
                            onClick={async () => {
                              await api.post(`/api/v1/gates/${gate.gate_id}/open`, {
                                reason: "manual open from overview",
                              });
                              void gates.refetch();
                            }}
                          >
                            Open
                          </Button>
                          <Button
                            size="sm"
                            onClick={async () => {
                              await api.post(`/api/v1/gates/${gate.gate_id}/close`, {
                                reason: "manual close from overview",
                              });
                              void gates.refetch();
                            }}
                          >
                            Close
                          </Button>
                        </>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Nodes">
            <div className="flex flex-wrap gap-1.5">
              {(nodes.data ?? []).map((node) => {
                const status = nodeStatus(node);
                return (
                  <span
                    key={node.id}
                    title={
                      status === "not_seen"
                        ? `${node.kind} · not seen yet`
                        : `${node.kind} · last seen ${fmtDateTime(node.last_seen)}`
                    }
                    className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs ${NODE_CHIP[status].chip}`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${NODE_CHIP[status].dot}`} />
                    {node.id}
                    {status !== "not_seen" && (
                      <span className="opacity-60">{fmtAge(node.age_s ?? Infinity)}</span>
                    )}
                  </span>
                );
              })}
              {(nodes.data ?? []).length === 0 && (
                <p className="text-sm text-slate-500 dark:text-slate-400">No nodes registered yet.</p>
              )}
            </div>
          </Card>

          <Card title="Activity">
            {ticker.length === 0 ? (
              <p className="text-sm text-slate-500 dark:text-slate-400">
                Waiting for events. Start the mock publisher to see traffic.
              </p>
            ) : (
              <ul className="space-y-1.5">
                {ticker.map((event, index) => (
                  <li key={index} className="flex items-start gap-2 text-xs">
                    <Badge
                      tone={
                        event.type === "session_mismatch" ||
                        event.type === "session_held" ||
                        event.type === "gate_reject"
                          ? "red"
                          : event.type === "alert"
                            ? "amber"
                            : "sky"
                      }
                    >
                      {labelise(event.type)}
                    </Badge>
                    <span className="min-w-0 flex-1 text-slate-600 dark:text-slate-300">
                      {describe(event)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <SlotSheet slot={selected} onClose={() => setSelected(null)} />
    </div>
  );
}

/** " · motorbike, registered tag", from what the event carries. */
function tags(data: Record<string, unknown>): string {
  const parts = [
    typeof data.vehicle_class === "string" ? data.vehicle_class : null,
    data.card_kind === "registered" ? "registered tag" : null,
  ].filter(Boolean);
  return parts.length ? ` · ${parts.join(", ")}` : "";
}

function describe(event: LiveEvent): string {
  const data = (event.data ?? {}) as Record<string, unknown>;
  switch (event.type) {
    case "session_pending":
      return `Capture at ${data.gate_id}: ${data.plate ?? "UNKNOWN plate"}${tags(data)}`;
    case "session_open":
      return `Session ${data.session_id} opened with card ${data.card_uid}${tags(data)}`;
    case "session_closed":
      return `Session ${data.session_id} closed · fee ${data.fee ?? "—"}${tags(data)}`;
    case "session_mismatch":
      return `Plate mismatch: expected ${data.expected_plate ?? data.plate_in}, out ${data.plate_out} — barrier held${tags(data)}`;
    case "session_held": {
      const reason = holdReasonLabel(data.reason as ExitHoldReason) ?? data.reason;
      const since = typeof data.ts === "string" ? heldFor(data.ts, new Date()) : "";
      return `Exit held at ${data.gate_id} (session ${data.session_id}): ${reason}${since ? ` · held ${since}` : ""}${tags(data)}`;
    }
    case "gate_reject":
      return `Rejected at ${data.gate_id}: ${data.reason}`;
    case "alert":
      return String(data.message ?? "");
    default:
      return JSON.stringify(data).slice(0, 120);
  }
}

function SlotSheet({ slot, onClose }: { slot: Slot | null; onClose: () => void }) {
  const history = useQuery({
    queryKey: ["slot-history", slot?.id],
    queryFn: () =>
      api.get<SlotHistoryPoint[]>(`/api/v1/slots/${slot!.id}/history${qs({ limit: 60 })}`),
    enabled: Boolean(slot),
  });

  // Spec 2026-09-19 section 5.1: 896 px. At md and wider, the sensors stand in
  // a 320 px column and the events fill the other column's height, scrolling on
  // their own; below md, one column, as before.
  return (
    <Sheet
      open={Boolean(slot)}
      onClose={onClose}
      title={`Slot ${slot?.code ?? ""}`}
      width="max-w-4xl"
    >
      {slot && (
        <div className="grid gap-4 md:h-[calc(100dvh_-_6rem)] md:grid-cols-[320px_minmax(0,1fr)]">
          <div className="space-y-4">
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Vehicle class: <strong className="capitalize">{slot.accepts}</strong>
            </p>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-1">
              <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <p className="text-xs uppercase text-slate-500 dark:text-slate-400">Camera</p>
                <p className="flex items-center gap-2 text-lg font-semibold">
                  <StateDot state={slot.camera_state ?? "unknown"} />
                  {slot.camera_state ?? "unknown"}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  fill_ratio {slot.fill_ratio?.toFixed(3) ?? "—"}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <p className="text-xs uppercase text-slate-500 dark:text-slate-400">Ultrasonic</p>
                <p className="flex items-center gap-2 text-lg font-semibold">
                  <StateDot state={slot.ultrasonic_state ?? "unknown"} />
                  {slot.ultrasonic_state ?? "unknown"}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  distance {slot.distance_mm ?? "—"} mm
                </p>
              </div>
            </div>

            <p className="text-xs text-slate-500 dark:text-slate-400">
              Displayed state comes from <strong>{slot.primary_source}</strong> (primary);{" "}
              currently sourced from <strong>{slot.source ?? "none"}</strong>.
              {slot.disagree && (
                <span className="ml-1 text-amber-600">The two sources disagree right now.</span>
              )}
            </p>
          </div>

          <div className="flex min-h-0 flex-col">
            <h3 className="mb-2 text-sm font-semibold">Recent events, both sources</h3>
            {history.isLoading ? (
              <Spinner />
            ) : (
              <ul className="max-h-96 space-y-1 overflow-y-auto text-xs md:max-h-none md:min-h-0 md:flex-1">
                {(history.data ?? []).map((point, index) => (
                  <li
                    key={index}
                    className="flex items-center justify-between gap-2 rounded border border-slate-100 px-2 py-1 dark:border-slate-800"
                  >
                    <span className="text-slate-500 dark:text-slate-400">{fmtDateTime(point.ts)}</span>
                    <Badge tone={point.source === "camera" ? "sky" : "violet"}>
                      {point.source}
                    </Badge>
                    <span className="flex items-center gap-1">
                      <StateDot state={point.state} />
                      {point.state}
                    </span>
                    <span className="text-slate-500 dark:text-slate-400">
                      {point.fill_ratio !== null
                        ? `fill ${point.fill_ratio.toFixed(2)}`
                        : point.distance_mm !== null
                          ? `${point.distance_mm} mm`
                          : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Sheet>
  );
}
