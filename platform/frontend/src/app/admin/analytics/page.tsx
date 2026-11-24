"use client";

/** Analytics - doc 06 section 7.7, FR-8.7. */

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { chartColors } from "@/lib/chart-theme";
import { useTheme } from "@/components/theme-toggle";
import { api, qs } from "@/lib/api";
import { DOW, fmtDayHour, fmtDuration } from "@/lib/format";
import { Card, ErrorNote, Field, Kpi, Spinner, inputClass } from "@/components/ui";
import type {
  DistributionItem,
  DwellStats,
  HeatmapCell,
  OccupancyPoint,
  SlotTurnover,
  TrafficPoint,
} from "@/lib/types";

const RANGES = [
  { label: "Last 24 hours", hours: 24, bucket: "1h" },
  { label: "Last 7 days", hours: 24 * 7, bucket: "6h" },
  { label: "Last 30 days", hours: 24 * 30, bucket: "1d" },
];

export default function AnalyticsPage() {
  const [theme] = useTheme();
  const c = chartColors(theme);
  const [rangeIndex, setRangeIndex] = useState(1);
  const range = RANGES[rangeIndex];
  const to = new Date();
  const from = new Date(to.getTime() - range.hours * 3600_000);
  const window = { from: from.toISOString(), to: to.toISOString() };

  const occupancy = useQuery({
    queryKey: ["occupancy", rangeIndex],
    queryFn: () =>
      api.get<OccupancyPoint[]>(`/api/v1/stats/occupancy${qs({ ...window, bucket: range.bucket })}`),
  });
  const traffic = useQuery({
    queryKey: ["traffic", rangeIndex],
    queryFn: () =>
      api.get<TrafficPoint[]>(`/api/v1/stats/traffic${qs({ ...window, bucket: range.bucket })}`),
  });
  const dwell = useQuery({
    queryKey: ["dwell", rangeIndex],
    queryFn: () => api.get<DwellStats>(`/api/v1/stats/dwell${qs(window)}`),
  });
  const types = useQuery({
    queryKey: ["dist-type", rangeIndex],
    queryFn: () =>
      api.get<DistributionItem[]>(`/api/v1/stats/distribution${qs({ ...window, dim: "type" })}`),
  });
  const colours = useQuery({
    queryKey: ["dist-color", rangeIndex],
    queryFn: () =>
      api.get<DistributionItem[]>(`/api/v1/stats/distribution${qs({ ...window, dim: "color" })}`),
  });
  const heatmap = useQuery({
    queryKey: ["heatmap", rangeIndex],
    queryFn: () => api.get<HeatmapCell[]>(`/api/v1/stats/heatmap${qs(window)}`),
  });
  const turnover = useQuery({
    queryKey: ["turnover", rangeIndex],
    queryFn: () => api.get<SlotTurnover[]>(`/api/v1/stats/turnover${qs(window)}`),
  });

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Analytics</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Bucketed in Asia/Ho_Chi_Minh. Simulated rows are excluded.
          </p>
        </div>
        <Field label="Range">
          <select
            className={inputClass}
            value={rangeIndex}
            onChange={(e) => setRangeIndex(Number(e.target.value))}
          >
            {RANGES.map((option, index) => (
              <option key={option.label} value={index}>
                {option.label}
              </option>
            ))}
          </select>
        </Field>
      </header>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Sessions closed" value={dwell.data?.count ?? "—"} />
        <Kpi label="Median dwell" value={fmtDuration(dwell.data?.median_s)} tone="sky" />
        <Kpi label="p95 dwell" value={fmtDuration(dwell.data?.p95_s)} tone="amber" />
        <Kpi
          label="Peak occupancy"
          value={
            occupancy.data?.length
              ? `${Math.max(...occupancy.data.map((p) => p.occupancy_pct)).toFixed(0)} %`
              : "—"
          }
          tone="red"
        />
      </div>

      <Card title="Occupancy over time">
        {occupancy.isLoading ? (
          <Spinner />
        ) : occupancy.error ? (
          <ErrorNote error={occupancy.error} />
        ) : (
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={occupancy.data}>
                <CartesianGrid strokeDasharray="3 3" stroke={c.grid} />
                <XAxis dataKey="bucket" tickFormatter={fmtDayHour} tick={{ fill: c.tick, fontSize: 11 }} minTickGap={40} />
                <YAxis unit="%" domain={[0, 100]} tick={{ fill: c.tick, fontSize: 11 }} />
                <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }} labelFormatter={(v) => fmtDayHour(String(v))} />
                <Area
                  type="monotone"
                  dataKey="occupancy_pct"
                  name="Occupancy"
                  stroke="#0EA5E9"
                  fill="rgba(14,165,233,0.25)"
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Entries and exits">
          {traffic.isLoading ? (
            <Spinner />
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={traffic.data}>
                  <CartesianGrid strokeDasharray="3 3" stroke={c.grid} />
                  <XAxis dataKey="bucket" tickFormatter={fmtDayHour} tick={{ fill: c.tick, fontSize: 11 }} minTickGap={40} />
                  <YAxis tick={{ fill: c.tick, fontSize: 11 }} allowDecimals={false} />
                  <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }} labelFormatter={(v) => fmtDayHour(String(v))} />
                  <Legend formatter={(v) => <span style={{ color: c.tick }}>{v}</span>} />
                  <Bar dataKey="entries" name="Entries" fill="#22C55E" isAnimationActive={false} />
                  <Bar dataKey="exits" name="Exits" fill="#F97316" isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card title="Dwell-time distribution">
          {dwell.isLoading ? (
            <Spinner />
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={dwell.data?.histogram ?? []}>
                  <CartesianGrid strokeDasharray="3 3" stroke={c.grid} />
                  <XAxis
                    dataKey="lower_s"
                    tickFormatter={(v) => fmtDuration(Number(v))}
                    tick={{ fill: c.tick, fontSize: 11 }}
                  />
                  <YAxis tick={{ fill: c.tick, fontSize: 11 }} allowDecimals={false} />
                  <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }}
                    labelFormatter={(v) => `from ${fmtDuration(Number(v))}`}
                    formatter={(value) => [`${value} sessions`, "count"]}
                  />
                  <Bar dataKey="count" fill="#8B5CF6" isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card title="Vehicle type distribution">
          {types.isLoading ? (
            <Spinner />
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={types.data} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke={c.grid} />
                  <XAxis type="number" tick={{ fill: c.tick, fontSize: 11 }} allowDecimals={false} />
                  <YAxis type="category" dataKey="label" width={110} tick={{ fill: c.tick, fontSize: 11 }} />
                  <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }} />
                  <Bar dataKey="count" fill="#0EA5E9" isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card title="Colour distribution">
          {colours.isLoading ? (
            <Spinner />
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={colours.data} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke={c.grid} />
                  <XAxis type="number" tick={{ fill: c.tick, fontSize: 11 }} allowDecimals={false} />
                  <YAxis type="category" dataKey="label" width={110} tick={{ fill: c.tick, fontSize: 11 }} />
                  <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }} itemStyle={{ color: c.tooltipText }} />
                  {/* Each bar is drawn in the colour it represents. */}
                  <Bar dataKey="count" isAnimationActive={false}>
                    {(colours.data ?? []).map((item) => (
                      <Cell key={item.key} fill={item.hex ?? "#94A3B8"} stroke={c.swatchOutline} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
      </div>

      <Card title="Peak-hour heatmap (local time)">
        {heatmap.isLoading ? <Spinner /> : <Heatmap cells={heatmap.data ?? []} />}
      </Card>

      <Card title="Slot turnover">
        {turnover.isLoading ? (
          <Spinner />
        ) : (
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={turnover.data}>
                <CartesianGrid strokeDasharray="3 3" stroke={c.grid} />
                <XAxis dataKey="code" tick={{ fill: c.tick, fontSize: 11 }} />
                <YAxis tick={{ fill: c.tick, fontSize: 11 }} allowDecimals={false} />
                <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }}
                  formatter={(value, name) =>
                    name === "total_occupied_s"
                      ? [fmtDuration(Number(value)), "occupied for"]
                      : [value, "occupations"]
                  }
                />
                <Bar dataKey="occupations" fill="#14B8A6" isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>
    </div>
  );
}

function Heatmap({ cells }: { cells: HeatmapCell[] }) {
  if (cells.length === 0) {
    return <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">No data in this range.</p>;
  }
  const lookup = new Map(cells.map((c) => [`${c.dow}-${c.hour}`, c]));
  const max = Math.max(...cells.map((c) => c.occupancy_pct), 1);

  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-0.5 text-[10px]">
        <thead>
          <tr>
            <th />
            {Array.from({ length: 24 }, (_, hour) => (
              <th key={hour} className="w-6 text-slate-500 dark:text-slate-400">
                {hour}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {DOW.map((day, dow) => (
            <tr key={day}>
              <td className="pr-1 text-right font-medium text-slate-500 dark:text-slate-400">{day}</td>
              {Array.from({ length: 24 }, (_, hour) => {
                const cell = lookup.get(`${dow}-${hour}`);
                const intensity = cell ? cell.occupancy_pct / max : 0;
                return (
                  <td
                    key={hour}
                    title={
                      cell
                        ? `${day} ${hour}:00 — ${cell.occupancy_pct.toFixed(0)} % (${cell.samples} samples)`
                        : `${day} ${hour}:00 — no data`
                    }
                    className="h-6 w-6 rounded"
                    style={{
                      backgroundColor: cell
                        ? `rgba(14,165,233,${0.08 + 0.9 * intensity})`
                        : "rgba(148,163,184,0.12)",
                    }}
                  />
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
