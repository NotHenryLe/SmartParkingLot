"use client";

/** Device inventory - doc 06 section 7.6, FR-8.6. Offline nodes sort to the top. */

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from "recharts";

import { api, can, tokens } from "@/lib/api";
import { fmtAge, fmtDateTime } from "@/lib/format";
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
  const [selected, setSelected] = useState<Node | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const nodes = useQuery({
    queryKey: ["nodes"],
    queryFn: () => api.get<Node[]>("/api/v1/nodes"),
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

  if (nodes.isLoading) return <Spinner />;
  if (nodes.error) return <ErrorNote error={nodes.error} />;

  const offline = (nodes.data ?? []).filter((n) => !n.online);

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Devices</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          {nodes.data?.length ?? 0} node(s) ·{" "}
          {offline.length > 0 ? (
            <span className="text-rose-600 dark:text-rose-400">{offline.length} offline</span>
          ) : (
            <span className="text-emerald-600 dark:text-emerald-400">all online</span>
          )}
        </p>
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
          {(nodes.data ?? []).map((node) => (
            <tr
              key={node.id}
              className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/60"
              onClick={() => setSelected(node)}
            >
              <td className="px-3 py-2 font-mono font-medium">{node.id}</td>
              <td className="px-3 py-2">{node.kind}</td>
              <td className="px-3 py-2">
                <Badge tone={node.online ? "green" : "red"}>
                  {node.online ? "online" : "offline"}
                </Badge>
              </td>
              <td className="px-3 py-2 whitespace-nowrap">
                {fmtDateTime(node.last_seen)}
                <span className="ml-1 text-xs text-slate-500">
                  ({fmtAge(node.age_s ?? Infinity)} ago)
                </span>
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
              <td className="px-3 py-2">
                {can(user?.role, "operator") && (
                  <Button
                    size="sm"
                    onClick={() => {
                      void restart(node.id);
                    }}
                  >
                    Restart
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>

      <Sheet open={Boolean(selected)} onClose={() => setSelected(null)} title={selected?.id ?? ""}>
        {selected && (
          <div className="space-y-4">
            <p className="text-sm text-slate-500">
              {selected.kind} · registered {fmtDateTime(selected.created_at)}
            </p>
            {health.isLoading ? (
              <Spinner />
            ) : (health.data ?? []).length === 0 ? (
              <p className="text-sm text-slate-500">No health samples in the last 24 h.</p>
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
  return (
    <div>
      <p className="mb-1 text-xs font-medium text-slate-600 dark:text-slate-300">{label}</p>
      <div className="h-24">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data}>
            <YAxis hide domain={["auto", "auto"]} />
            <Tooltip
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
