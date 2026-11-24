"use client";

/**
 * Device inventory - doc 06 section 7.6, FR-8.6. Nodes needing attention sort
 * first: offline, then not seen yet, then online - the API's order. Retired
 * nodes hide behind a toggle, and admins retire and restore nodes here (spec
 * 2026-10-01 sections 2.1 and 4).
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from "recharts";

import { chartColors } from "@/lib/chart-theme";
import { useTheme } from "@/components/theme-toggle";
import { api, can, tokens } from "@/lib/api";
import { fmtAge, fmtDateTime } from "@/lib/format";
import {
  STATUS_LABEL,
  STATUS_TONE,
  countStatuses,
  nodeStatus,
  nodeSummary,
} from "@/lib/node-status";
import { Badge, Button, Card, ErrorNote, Sheet, Spinner, Table } from "@/components/ui";
import type { Node } from "@/lib/types";

interface HealthPoint {
  ts: string;
  online: boolean;
  cpu_pct: number | null;
  mem_pct: number | null;
  temp_c: number | null;
  rssi: number | null;
}

export default function DevicesPage() {
  const user = tokens.user();
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<Node | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [showRetired, setShowRetired] = useState(false);

  // Retired nodes are always fetched, so the toggle can say how many there are.
  const nodes = useQuery({
    queryKey: ["nodes", "with-retired"],
    queryFn: () => api.get<Node[]>("/api/v1/nodes?include_retired=true"),
    refetchInterval: 15_000,
  });

  const health = useQuery({
    queryKey: ["node-health", selected?.id],
    queryFn: () => api.get<HealthPoint[]>(`/api/v1/nodes/${selected!.id}/health?hours=24`),
    enabled: Boolean(selected),
  });

  const restart = async (nodeId: string) => {
    try {
      const result = await api.post<{ detail: string }>(`/api/v1/nodes/${nodeId}/restart`);
      setNote(result.detail);
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "Restart failed");
    }
  };

  const changeRetirement = async (node: Node, action: "retire" | "restore") => {
    if (
      action === "retire" &&
      !window.confirm(
        `Retire ${node.id}? It leaves this list and the offline counts. Its health history is kept.`,
      )
    ) {
      return;
    }
    try {
      await api.post<Node>(`/api/v1/nodes/${node.id}/${action}`);
      setNote(
        action === "retire"
          ? `${node.id} retired.`
          : `${node.id} restored. It shows online again at its next heartbeat.`,
      );
      await queryClient.invalidateQueries({ queryKey: ["nodes"] });
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : `Could not ${action} ${node.id}`);
    }
  };

  if (nodes.isLoading) return <Spinner />;
  if (nodes.error) return <ErrorNote error={nodes.error} />;

  const all = nodes.data ?? [];
  const active = all.filter((node) => !node.retired_at);
  const retiredCount = all.length - active.length;
  const counts = countStatuses(active);
  const shown = showRetired ? all : active;
  const summaryTone =
    counts.offline > 0
      ? "text-rose-600 dark:text-rose-400"
      : counts.not_seen > 0
        ? "text-slate-600 dark:text-slate-300"
        : "text-emerald-600 dark:text-emerald-400";

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Devices</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            {active.length} node(s) · <span className={summaryTone}>{nodeSummary(counts)}</span>
          </p>
        </div>
        {retiredCount > 0 && (
          <Button size="sm" onClick={() => setShowRetired((value) => !value)}>
            {showRetired ? "Hide retired" : `Show retired (${retiredCount})`}
          </Button>
        )}
      </header>

      {note && (
        <p className="rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-800 dark:bg-sky-950/40 dark:text-sky-300">
          {note}
        </p>
      )}

      <Card>
        <Table
          head={["Node", "Kind", "State", "Last seen", "Firmware", "IP", "CPU", "Mem", "Temp", "RSSI", ""]}
        >
          {shown.map((node) => {
            const status = nodeStatus(node);
            const retired = status === "retired";
            return (
              <tr
                key={node.id}
                className={[
                  "cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/60",
                  retired ? "opacity-60" : "",
                ].join(" ")}
                onClick={() => setSelected(node)}
              >
                <td className="px-3 py-2 font-mono font-medium">{node.id}</td>
                <td className="px-3 py-2">{node.kind}</td>
                <td className="px-3 py-2">
                  <Badge tone={STATUS_TONE[status]}>
                    {retired ? `Retired ${fmtDateTime(node.retired_at)}` : STATUS_LABEL[status]}
                  </Badge>
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  {node.last_seen ? (
                    <>
                      {fmtDateTime(node.last_seen)}
                      <span className="ml-1 text-xs text-slate-500 dark:text-slate-400">
                        ({fmtAge(node.age_s ?? Infinity)} ago)
                      </span>
                    </>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="px-3 py-2">{node.fw_version ?? "—"}</td>
                <td className="px-3 py-2">{node.ip ?? "—"}</td>
                <td className="px-3 py-2 tabular-nums">
                  {node.cpu_pct !== null ? `${node.cpu_pct.toFixed(0)} %` : "—"}
                </td>
                <td className="px-3 py-2 tabular-nums">
                  {node.mem_pct !== null ? `${node.mem_pct.toFixed(0)} %` : "—"}
                </td>
                <td className="px-3 py-2 tabular-nums">
                  {node.temp_c !== null ? `${node.temp_c.toFixed(0)} °C` : "—"}
                </td>
                <td className="px-3 py-2 tabular-nums">{node.rssi ?? "—"}</td>
                {/* The actions must not also open the health sheet. */}
                <td className="px-3 py-2" onClick={(event) => event.stopPropagation()}>
                  <div className="flex gap-1.5">
                    {!retired && can(user?.role, "operator") && (
                      <Button
                        size="sm"
                        onClick={() => {
                          void restart(node.id);
                        }}
                      >
                        Restart
                      </Button>
                    )}
                    {can(user?.role, "admin") && (
                      <Button
                        size="sm"
                        onClick={() => {
                          void changeRetirement(node, retired ? "restore" : "retire");
                        }}
                      >
                        {retired ? "Restore" : "Retire"}
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </Table>
      </Card>

      <Sheet open={Boolean(selected)} onClose={() => setSelected(null)} title={selected?.id ?? ""}>
        {selected && (
          <div className="space-y-4">
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {selected.kind} · registered {fmtDateTime(selected.created_at)}
            </p>
            {health.isLoading ? (
              <Spinner />
            ) : (health.data ?? []).length === 0 ? (
              <p className="text-sm text-slate-500 dark:text-slate-400">No health samples in the last 24 h.</p>
            ) : (
              <>
                <Sparkline data={health.data!} field="cpu_pct" label="CPU %" colour="#0EA5E9" />
                <Sparkline data={health.data!} field="mem_pct" label="Memory %" colour="#8B5CF6" />
                <Sparkline data={health.data!} field="temp_c" label="Temperature °C" colour="#F97316" />
                <Sparkline data={health.data!} field="rssi" label="RSSI dBm" colour="#10B981" />
              </>
            )}
          </div>
        )}
      </Sheet>
    </div>
  );
}

function Sparkline({
  data,
  field,
  label,
  colour,
}: {
  data: HealthPoint[];
  field: keyof HealthPoint;
  label: string;
  colour: string;
}) {
  const [theme] = useTheme();
  const c = chartColors(theme);
  return (
    <div>
      <p className="mb-1 text-xs font-medium text-slate-600 dark:text-slate-300">{label}</p>
      <div className="h-24">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data}>
            <YAxis hide domain={["auto", "auto"]} />
            <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }}
              labelFormatter={(_, payload) =>
                payload?.[0] ? fmtDateTime(String(payload[0].payload.ts)) : ""
              }
            />
            <Line
              type="monotone"
              dataKey={field as string}
              stroke={colour}
              dot={false}
              strokeWidth={1.5}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
