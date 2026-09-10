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
import { useCallback, useMemo, useState } from "react";

import { api, can, qs, tokens } from "@/lib/api";
import { useAdminEvents, useAvailability } from "@/lib/live";
import { ageSeconds, fmtAge, fmtDateTime, fmtTime, labelise } from "@/lib/format";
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
import type {
  Alert,
  GateStatus,
  LiveEvent,
  Node,
  Slot,
  SlotHistoryPoint,
  SlotState,
} from "@/lib/types";

type SourceView = "camera" | "ultrasonic" | "both";

function shownState(slot: Slot, view: SourceView): SlotState {
  if (view === "camera") return slot.camera_state ?? "unknown";
  if (view === "ultrasonic") return slot.ultrasonic_state ?? "unknown";
  return slot.state;
}

export default function OverviewPage() {
  const queryClient = useQueryClient();
  const { data: availability } = useAvailability();
  const [view, setView] = useState<SourceView>("both");
  const [selected, setSelected] = useState<Slot | null>(null);
  const [ticker, setTicker] = useState<LiveEvent[]>([]);
  const user = tokens.user();

  const onEvent = useCallback(
    (event: LiveEvent) => {
      if (["slot_state", "node_health", "gate_status"].includes(event.type)) {
        void queryClient.invalidateQueries({ queryKey: ["slots"] });
        void queryClient.invalidateQueries({ queryKey: ["nodes"] });
        void queryClient.invalidateQueries({ queryKey: ["gates"] });
      }
      if (event.type.startsWith("session_") || event.type === "gate_reject") {
        void queryClient.invalidateQueries({ queryKey: ["summary"] });
        setTicker((current) => [event, ...current].slice(0, 20));
      }
      if (event.type === "alert") {
        void queryClient.invalidateQueries({ queryKey: ["alerts"] });
        setTicker((current) => [event, ...current].slice(0, 20));
      }
    },
    [queryClient],
  );
  const connection = useAdminEvents(onEvent);

  const slots = useQuery({
    queryKey: ["slots"],
    queryFn: () => api.get<Slot[]>("/api/v1/slots"),
    refetchInterval: 15_000,
  });
  const nodes = useQuery({
    queryKey: ["nodes"],
    queryFn: () => api.get<Node[]>("/api/v1/nodes"),
    refetchInterval: 20_000,
  });
  const gates = useQuery({
    queryKey: ["gates"],
    queryFn: () => api.get<GateStatus[]>("/api/v1/gates"),
    refetchInterval: 20_000,
  });
  const alerts = useQuery({
    queryKey: ["alerts"],
    queryFn: () => api.get<{ items: Alert[] }>("/api/v1/alerts?unacknowledged_only=true"),
    refetchInterval: 30_000,
  });
  const summary = useQuery({
    queryKey: ["summary"],
    queryFn: () =>
      api.get<{ vehicles_inside: number; needs_review: number; entries_today: number }>(
        "/api/v1/stats/summary",
      ),
    refetchInterval: 30_000,
  });

  const counts = useMemo(() => {
    const list = slots.data ?? [];
    const tally = { total: list.length, free: 0, occupied: 0, unknown: 0, disagree: 0 };
    for (const slot of list) {
      const state = shownState(slot, view);
      if (state === "free") tally.free += 1;
      else if (state === "occupied") tally.occupied += 1;
      else tally.unknown += 1;
      if (slot.disagree) tally.disagree += 1;
    }
    return tally;
  }, [slots.data, view]);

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
                <span className="text-amber-700/70">{fmtTime(alert.ts)}</span>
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

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Total slots" value={counts.total} />
        <Kpi label="Free" value={counts.free} tone="green" />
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
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card
          className="xl:col-span-2"
          title="Lot map"
          action={
            view === "both" && counts.disagree > 0 ? (
              <Badge tone="amber">{counts.disagree} source disagreement(s)</Badge>
            ) : null
          }
        >
          {slots.isLoading ? (
            <Spinner />
          ) : slots.error ? (
            <ErrorNote error={slots.error} />
          ) : (
            <LotMap
              slots={slots.data ?? []}
              view={view}
              onSelect={setSelected}
            />
          )}
        </Card>

        <div className="space-y-4">
          <Card title="Gates">
            {(gates.data ?? []).length === 0 ? (
              <p className="text-sm text-slate-500">No gate has reported status yet.</p>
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
                      <p className="text-xs text-slate-500">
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
              {(nodes.data ?? []).map((node) => (
                <span
                  key={node.id}
                  title={`${node.kind} · last seen ${fmtDateTime(node.last_seen)}`}
                  className={[
                    "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs",
                    node.online
                      ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300"
                      : "bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300",
                  ].join(" ")}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${node.online ? "bg-emerald-500" : "bg-rose-500"}`}
                  />
                  {node.id}
                  <span className="opacity-60">{fmtAge(node.age_s ?? Infinity)}</span>
                </span>
              ))}
              {(nodes.data ?? []).length === 0 && (
                <p className="text-sm text-slate-500">No nodes registered yet.</p>
              )}
            </div>
          </Card>

          <Card title="Activity">
            {ticker.length === 0 ? (
              <p className="text-sm text-slate-500">
                Waiting for events. Start the mock publisher to see traffic.
              </p>
            ) : (
              <ul className="space-y-1.5">
                {ticker.map((event, index) => (
                  <li key={index} className="flex items-start gap-2 text-xs">
                    <Badge
                      tone={
                        event.type === "session_mismatch" || event.type === "gate_reject"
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

function describe(event: LiveEvent): string {
  const data = (event.data ?? {}) as Record<string, unknown>;
  switch (event.type) {
    case "session_pending":
      return `Capture at ${data.gate_id}: ${data.plate ?? "UNKNOWN plate"}`;
    case "session_open":
      return `Session ${data.session_id} opened with card ${data.card_uid}`;
    case "session_closed":
      return `Session ${data.session_id} closed · fee ${data.fee ?? "—"}`;
    case "session_mismatch":
      return `Plate mismatch: in ${data.plate_in}, out ${data.plate_out} — barrier held`;
    case "gate_reject":
      return `Rejected at ${data.gate_id}: ${data.reason}`;
    case "alert":
      return String(data.message ?? "");
    default:
      return JSON.stringify(data).slice(0, 120);
  }
}

/**
 * The lot map, drawn from slots.polygon in normalised image coordinates.
 *
 * Slots with no polygon are laid out on a fallback grid rather than being
 * dropped: an uncalibrated slot still has a state worth showing, and hiding it
 * would silently shrink the lot.
 */
function LotMap({
  slots,
  view,
  onSelect,
}: {
  slots: Slot[];
  view: SourceView;
  onSelect: (slot: Slot) => void;
}) {
  const withPolygon = slots.filter((slot) => slot.polygon && slot.polygon.length >= 3);
  const without = slots.filter((slot) => !slot.polygon || slot.polygon.length < 3);

  const fill = (slot: Slot) => {
    const state = shownState(slot, view);
    if (state === "free") return "rgba(34,197,94,0.35)";
    if (state === "occupied") return "rgba(239,68,68,0.4)";
    return "rgba(100,116,139,0.3)";
  };

  return (
    <div className="space-y-3">
      {withPolygon.length > 0 && (
        <svg
          viewBox="0 0 1000 620"
          className="w-full rounded-lg bg-slate-100 dark:bg-slate-950"
          role="img"
          aria-label="Parking lot map"
        >
          <defs>
            <pattern id="hatch" width="8" height="8" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">
              <line x1="0" y1="0" x2="0" y2="8" stroke="rgba(148,163,184,0.6)" strokeWidth="3" />
            </pattern>
          </defs>
          {withPolygon.map((slot) => {
            const points = slot
              .polygon!.map(([x, y]) => `${x * 1000},${y * 620}`)
              .join(" ");
            const state = shownState(slot, view);
            const centreX =
              (slot.polygon!.reduce((sum, [x]) => sum + x, 0) / slot.polygon!.length) * 1000;
            const centreY =
              (slot.polygon!.reduce((sum, [, y]) => sum + y, 0) / slot.polygon!.length) * 620;
            return (
              <g
                key={slot.id}
                onClick={() => onSelect(slot)}
                className="cursor-pointer"
                role="button"
              >
                <polygon
                  points={points}
                  fill={state === "unknown" ? "url(#hatch)" : fill(slot)}
                  // Amber outline where the two sources contradict each other.
                  stroke={view === "both" && slot.disagree ? "#F59E0B" : "rgba(100,116,139,0.7)"}
                  strokeWidth={view === "both" && slot.disagree ? 4 : 1.5}
                />
                <text
                  x={centreX}
                  y={centreY}
                  textAnchor="middle"
                  dominantBaseline="middle"
                  className="fill-slate-700 text-[22px] font-bold dark:fill-slate-200"
                >
                  {slot.code}
                </text>
              </g>
            );
          })}
        </svg>
      )}

      {without.length > 0 && (
        <div>
          <p className="mb-1.5 text-xs text-slate-500">
            No polygon drawn yet — calibrate these on the Zones page:
          </p>
          <div className="flex flex-wrap gap-1.5">
            {without.map((slot) => (
              <button
                key={slot.id}
                onClick={() => onSelect(slot)}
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
  );
}

function SlotSheet({ slot, onClose }: { slot: Slot | null; onClose: () => void }) {
  const history = useQuery({
    queryKey: ["slot-history", slot?.id],
    queryFn: () =>
      api.get<SlotHistoryPoint[]>(`/api/v1/slots/${slot!.id}/history${qs({ limit: 60 })}`),
    enabled: Boolean(slot),
  });

  return (
    <Sheet open={Boolean(slot)} onClose={onClose} title={`Slot ${slot?.code ?? ""}`}>
      {slot && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
              <p className="text-xs uppercase text-slate-500">Camera</p>
              <p className="flex items-center gap-2 text-lg font-semibold">
                <StateDot state={slot.camera_state ?? "unknown"} />
                {slot.camera_state ?? "unknown"}
              </p>
              <p className="text-xs text-slate-500">
                fill_ratio {slot.fill_ratio?.toFixed(3) ?? "—"}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
              <p className="text-xs uppercase text-slate-500">Ultrasonic</p>
              <p className="flex items-center gap-2 text-lg font-semibold">
                <StateDot state={slot.ultrasonic_state ?? "unknown"} />
                {slot.ultrasonic_state ?? "unknown"}
              </p>
              <p className="text-xs text-slate-500">
                distance {slot.distance_mm ?? "—"} mm
              </p>
            </div>
          </div>

          <p className="text-xs text-slate-500">
            Displayed state comes from <strong>{slot.primary_source}</strong> (primary);{" "}
            currently sourced from <strong>{slot.source ?? "none"}</strong>.
            {slot.disagree && (
              <span className="ml-1 text-amber-600">The two sources disagree right now.</span>
            )}
          </p>

          <div>
            <h3 className="mb-2 text-sm font-semibold">Recent events, both sources</h3>
            {history.isLoading ? (
              <Spinner />
            ) : (
              <ul className="max-h-96 space-y-1 overflow-y-auto text-xs">
                {(history.data ?? []).map((point, index) => (
                  <li
                    key={index}
                    className="flex items-center justify-between gap-2 rounded border border-slate-100 px-2 py-1 dark:border-slate-800"
                  >
                    <span className="text-slate-500">{fmtDateTime(point.ts)}</span>
                    <Badge tone={point.source === "camera" ? "sky" : "violet"}>
                      {point.source}
                    </Badge>
                    <span className="flex items-center gap-1">
                      <StateDot state={point.state} />
                      {point.state}
                    </span>
                    <span className="text-slate-500">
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
