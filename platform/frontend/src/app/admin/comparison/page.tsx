"use client";

/**
 * The comparison study - doc 06 section 7.8, FR-10.
 *
 * Everything here reads from slot_events, where both sources wrote independently
 * and neither overwrote the other (AD-3). That is the whole reason this page can
 * exist as queries rather than as a separate experiment.
 *
 * The cost/scalability calculator hard-codes nothing: the report author changes
 * the assumptions on screen and the curves move, so the numbers in the write-up
 * are traceable to stated inputs rather than to a spreadsheet nobody kept.
 */

import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { chartColors } from "@/lib/chart-theme";
import { useTheme } from "@/components/theme-toggle";
import { api, can, qs, tokens } from "@/lib/api";
import { fmtDateTime, fmtRatio } from "@/lib/format";
import {
  Badge,
  Button,
  Card,
  ErrorNote,
  Field,
  Kpi,
  Spinner,
  Table,
  inputClass,
} from "@/components/ui";
import type {
  Disagreement,
  EvaluationMetrics,
  Slot,
  SourceMetrics,
  ThresholdSweepPoint,
} from "@/lib/types";

const RANGES = [
  { label: "Last 7 days", days: 7 },
  { label: "Last 30 days", days: 30 },
  { label: "Last 90 days", days: 90 },
];

export default function ComparisonPage() {
  const [theme] = useTheme();
  const c = chartColors(theme);
  const user = tokens.user();
  const [rangeIndex, setRangeIndex] = useState(1);
  const to = useMemo(() => new Date(), []);
  const from = new Date(to.getTime() - RANGES[rangeIndex].days * 86400_000);
  const window = { from: from.toISOString(), to: to.toISOString() };

  const metrics = useQuery({
    queryKey: ["eval-metrics", rangeIndex],
    queryFn: () => api.get<EvaluationMetrics>(`/api/v1/evaluation/metrics${qs(window)}`),
  });
  const disagreements = useQuery({
    queryKey: ["eval-disagreements", rangeIndex],
    queryFn: () =>
      api.get<Disagreement[]>(`/api/v1/evaluation/disagreements${qs({ ...window, limit: 300 })}`),
  });
  const sweep = useQuery({
    queryKey: ["eval-sweep", rangeIndex],
    queryFn: () => api.get<ThresholdSweepPoint[]>(`/api/v1/evaluation/threshold_sweep${qs(window)}`),
  });
  const coverage = useQuery({
    queryKey: ["eval-coverage", rangeIndex],
    queryFn: () =>
      api.get<{
        events_by_source: Record<string, number>;
        paired_observations: Record<string, number>;
        target_per_source: number;
      }>(`/api/v1/evaluation/coverage${qs(window)}`),
  });

  const overall = (metrics.data?.metrics ?? []).filter((m) => m.period === "all");
  const camera = overall.find((m) => m.source === "camera");
  const ultrasonic = overall.find((m) => m.source === "ultrasonic");

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">
            Comparison study
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Camera + deep learning versus ultrasonic, scored against operator ground
            truth. Simulated rows excluded.
          </p>
        </div>
        <Field label="Period">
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
        <Kpi
          label="Camera accuracy"
          value={camera?.accuracy !== null && camera ? `${(camera.accuracy! * 100).toFixed(1)} %` : "—"}
          hint={`${camera?.n ?? 0} paired observations`}
          tone="sky"
        />
        <Kpi
          label="Ultrasonic accuracy"
          value={
            ultrasonic?.accuracy !== null && ultrasonic
              ? `${(ultrasonic.accuracy! * 100).toFixed(1)} %`
              : "—"
          }
          hint={`${ultrasonic?.n ?? 0} paired observations`}
          tone="amber"
        />
        <Kpi label="Disagreements" value={disagreements.data?.length ?? "—"} tone="red" />
        <Kpi
          label="Ground truth"
          value={coverage.data?.events_by_source?.ground_truth ?? "—"}
          hint={`target ${coverage.data?.target_per_source ?? 1000} per source (FR-10.2)`}
        />
      </div>

      {coverage.data &&
        Object.entries(coverage.data.paired_observations).some(
          ([, n]) => n < (coverage.data?.target_per_source ?? 1000),
        ) && (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
            FR-10.2 asks for at least {coverage.data.target_per_source} observations per
            source. Current paired counts:{" "}
            {Object.entries(coverage.data.paired_observations)
              .map(([source, n]) => `${source} ${n}`)
              .join(", ")}
            . Keep logging ground truth before quoting these figures in the report.
          </p>
        )}

      <div className="grid gap-4 lg:grid-cols-2">
        {["camera", "ultrasonic"].map((source) => {
          const entry = overall.find((m) => m.source === source);
          return (
            <Card key={source} title={`Confusion matrix — ${source} vs ground truth`}>
              {metrics.isLoading ? (
                <Spinner />
              ) : entry ? (
                <ConfusionGrid metrics={entry} />
              ) : (
                <p className="py-6 text-center text-sm text-slate-500 dark:text-slate-400">
                  No paired observations for this source yet.
                </p>
              )}
            </Card>
          );
        })}
      </div>

      <Card title="Metrics by period (FR-10.2, FR-5.9)">
        {metrics.isLoading ? (
          <Spinner />
        ) : metrics.error ? (
          <ErrorNote error={metrics.error} />
        ) : (
          <Table head={["Source", "Period", "n", "Accuracy", "Precision", "Recall", "F1"]}>
            {(metrics.data?.metrics ?? []).map((row, index) => (
              <tr key={index}>
                <td className="px-3 py-2">
                  <Badge tone={row.source === "camera" ? "sky" : "violet"}>{row.source}</Badge>
                </td>
                <td className="px-3 py-2 capitalize">{row.period}</td>
                <td className="px-3 py-2 tabular-nums">{row.n}</td>
                <td className="px-3 py-2 tabular-nums">{fmtRatio(row.accuracy, 4)}</td>
                <td className="px-3 py-2 tabular-nums">{fmtRatio(row.precision, 4)}</td>
                <td className="px-3 py-2 tabular-nums">{fmtRatio(row.recall, 4)}</td>
                <td className="px-3 py-2 tabular-nums">{fmtRatio(row.f1, 4)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <Card title="Latency to reflect a confirmed change (FR-10.3)">
        <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
          Measured from the operator&apos;s ground-truth assertion to the first event
          from that source carrying the asserted state. It therefore includes the
          operator&apos;s own reaction time and is an upper bound, not a sensor figure.
        </p>
        <Table head={["Source", "n", "Median", "p95", "Min", "Max"]}>
          {(metrics.data?.latency ?? []).map((row) => (
            <tr key={row.source}>
              <td className="px-3 py-2">
                <Badge tone={row.source === "camera" ? "sky" : "violet"}>{row.source}</Badge>
              </td>
              <td className="px-3 py-2 tabular-nums">{row.n}</td>
              <td className="px-3 py-2 tabular-nums">
                {row.median_ms ? `${(row.median_ms / 1000).toFixed(1)} s` : "—"}
              </td>
              <td className="px-3 py-2 tabular-nums">
                {row.p95_ms ? `${(row.p95_ms / 1000).toFixed(1)} s` : "—"}
              </td>
              <td className="px-3 py-2 tabular-nums">
                {row.min_ms ? `${(row.min_ms / 1000).toFixed(1)} s` : "—"}
              </td>
              <td className="px-3 py-2 tabular-nums">
                {row.max_ms ? `${(row.max_ms / 1000).toFixed(1)} s` : "—"}
              </td>
            </tr>
          ))}
        </Table>
      </Card>

      <Card title="Threshold sweep — accuracy as a function of T_occupied">
        <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
          Computed entirely from stored <code>fill_ratio</code> values. Because the
          ratio was persisted on every event rather than only the thresholded
          verdict, this needs no re-inference and no stored video.
        </p>
        {sweep.isLoading ? (
          <Spinner />
        ) : (sweep.data ?? []).length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500 dark:text-slate-400">
            No camera observations paired with ground truth yet.
          </p>
        ) : (
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={sweep.data}>
                <CartesianGrid strokeDasharray="3 3" stroke={c.grid} />
                <XAxis dataKey="threshold" tick={{ fill: c.tick, fontSize: 11 }} />
                <YAxis domain={[0, 1]} tick={{ fill: c.tick, fontSize: 11 }} />
                <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }} />
                <Legend formatter={(v) => <span style={{ color: c.tick }}>{v}</span>} />
                <Line dataKey="accuracy" name="Accuracy" stroke="#0EA5E9" dot={false} isAnimationActive={false} />
                <Line dataKey="precision" name="Precision" stroke="#22C55E" dot={false} isAnimationActive={false} />
                <Line dataKey="recall" name="Recall" stroke="#F97316" dot={false} isAnimationActive={false} />
                <Line dataKey="f1" name="F1" stroke="#8B5CF6" dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>

      <Card title="Disagreements (FR-10.7)">
        <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">
          Where the two sources contradicted each other, with the ground truth at
          that moment where one exists. The classic case — a non-vehicle obstacle
          the camera correctly ignores and the sonar reports as occupied — shows up
          here as camera <em>free</em> / ultrasonic <em>occupied</em>.
        </p>
        {disagreements.isLoading ? (
          <Spinner />
        ) : (
          <Table
            empty={(disagreements.data ?? []).length === 0}
            head={["When", "Slot", "Camera", "fill_ratio", "Ultrasonic", "distance", "Ground truth"]}
          >
            {(disagreements.data ?? []).slice(0, 100).map((row, index) => (
              <tr key={index}>
                <td className="px-3 py-1.5 whitespace-nowrap">{fmtDateTime(row.ts)}</td>
                <td className="px-3 py-1.5 font-medium">{row.slot_code}</td>
                <td className="px-3 py-1.5">{row.camera_state}</td>
                <td className="px-3 py-1.5 tabular-nums">{fmtRatio(row.camera_fill_ratio, 2)}</td>
                <td className="px-3 py-1.5">{row.ultrasonic_state}</td>
                <td className="px-3 py-1.5 tabular-nums">{row.ultrasonic_distance_mm ?? "—"} mm</td>
                <td className="px-3 py-1.5">
                  {row.ground_truth ? (
                    <Badge
                      tone={
                        row.ground_truth === row.camera_state
                          ? "sky"
                          : row.ground_truth === row.ultrasonic_state
                            ? "violet"
                            : "red"
                      }
                    >
                      {row.ground_truth}
                      {row.ground_truth === row.camera_state && " — camera right"}
                      {row.ground_truth === row.ultrasonic_state && " — sonar right"}
                    </Badge>
                  ) : (
                    <span className="text-slate-400">not observed</span>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      {can(user?.role, "operator") && <GroundTruthLogger />}

      <CostCalculator />
    </div>
  );
}

function ConfusionGrid({ metrics }: { metrics: SourceMetrics }) {
  const { true_positive: tp, false_positive: fp, true_negative: tn, false_negative: fn } =
    metrics.confusion;
  const cell = (value: number, good: boolean) => (
    <td
      className="px-3 py-4 text-center text-lg font-bold tabular-nums"
      style={{
        backgroundColor: good ? "rgba(34,197,94,0.14)" : "rgba(239,68,68,0.14)",
      }}
    >
      {value}
    </td>
  );
  return (
    <div className="space-y-2">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-xs uppercase text-slate-500 dark:text-slate-400">
            <th />
            <th className="px-3 py-1">Predicted occupied</th>
            <th className="px-3 py-1">Predicted free</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th className="px-3 py-1 text-left text-xs uppercase text-slate-500 dark:text-slate-400">Truly occupied</th>
            {cell(tp, true)}
            {cell(fn, false)}
          </tr>
          <tr>
            <th className="px-3 py-1 text-left text-xs uppercase text-slate-500 dark:text-slate-400">Truly free</th>
            {cell(fp, false)}
            {cell(tn, true)}
          </tr>
        </tbody>
      </table>
      <p className="text-xs text-slate-500 dark:text-slate-400">
        n = {metrics.n} · accuracy {fmtRatio(metrics.accuracy, 4)} · F1{" "}
        {fmtRatio(metrics.f1, 4)}. An UNKNOWN reading is excluded rather than scored as
        wrong — it is an absent answer, and availability is reported separately (FR-10.6).
      </p>
    </div>
  );
}

function GroundTruthLogger() {
  const slots = useQuery({ queryKey: ["slots"], queryFn: () => api.get<Slot[]>("/api/v1/slots") });
  const [code, setCode] = useState("");
  const [state, setState] = useState<"free" | "occupied">("occupied");
  const [note, setNote] = useState<string | null>(null);

  const submit = async () => {
    try {
      const result = await api.post<{ detail: string }>("/api/v1/evaluation/ground_truth", {
        slot_code: code || slots.data?.[0]?.code,
        state,
      });
      setNote(result.detail);
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "Failed");
    }
  };

  return (
    <Card title="Log ground truth (FR-10.1)">
      <p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
        What is actually in the slot, right now, as observed by a person. Written to
        slot_events with source=ground_truth; it never changes what the dashboard
        displays, because an annotation is evidence about the sensors, not a
        substitute for them.
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Slot">
          <select className={inputClass} value={code} onChange={(e) => setCode(e.target.value)}>
            {(slots.data ?? []).map((slot) => (
              <option key={slot.id} value={slot.code}>
                {slot.code}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Observed state">
          <select
            className={inputClass}
            value={state}
            onChange={(e) => setState(e.target.value as "free" | "occupied")}
          >
            <option value="occupied">occupied</option>
            <option value="free">free</option>
          </select>
        </Field>
        <Button variant="primary" onClick={submit}>
          Record observation
        </Button>
        {note && <span className="text-xs text-slate-500 dark:text-slate-400">{note}</span>}
      </div>
    </Card>
  );
}

/**
 * Cost and scalability (FR-10.4, FR-10.5).
 *
 * Every input is editable, so the report's cost curves are reproducible from
 * stated assumptions rather than from a number somebody once typed into a
 * spreadsheet.
 */
function CostCalculator() {
  const [theme] = useTheme();
  const c = chartColors(theme);
  const [inputs, setInputs] = useState({
    slots: 10,
    sensorCost: 90_000,
    sensorNodeCost: 320_000,
    sensorsPerNode: 8,
    cameraCost: 1_450_000,
    slotsPerCamera: 10,
    computeCost: 3_200_000,
    camerasPerCompute: 2,
    cablingPerSlot: 45_000,
    labourHoursPerSensor: 0.75,
    labourHoursPerCamera: 2.5,
    labourRate: 120_000,
  });

  const set = (key: keyof typeof inputs, value: number) =>
    setInputs((current) => ({ ...current, [key]: value }));

  const curve = useMemo(() => {
    const points: { slots: number; ultrasonic: number; camera: number }[] = [];
    const step = Math.max(1, Math.round(inputs.slots / 10));
    for (let n = step; n <= Math.max(inputs.slots, 100); n += step) {
      const nodes = Math.ceil(n / Math.max(1, inputs.sensorsPerNode));
      const ultrasonic =
        n * inputs.sensorCost +
        nodes * inputs.sensorNodeCost +
        n * inputs.cablingPerSlot +
        n * inputs.labourHoursPerSensor * inputs.labourRate;

      const cameras = Math.ceil(n / Math.max(1, inputs.slotsPerCamera));
      const computes = Math.ceil(cameras / Math.max(1, inputs.camerasPerCompute));
      const camera =
        cameras * inputs.cameraCost +
        computes * inputs.computeCost +
        cameras * inputs.labourHoursPerCamera * inputs.labourRate;

      points.push({ slots: n, ultrasonic: Math.round(ultrasonic), camera: Math.round(camera) });
      if (n >= 100) break;
    }
    return points;
  }, [inputs]);

  const at = (n: number) => curve.find((p) => p.slots >= n) ?? curve[curve.length - 1];
  const pilot = at(inputs.slots);
  const hundred = at(100);

  return (
    <Card title="Cost and scalability (FR-10.4, FR-10.5)">
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-2 lg:col-span-1">
          {(
            [
              ["slots", "Slots in the pilot"],
              ["sensorCost", "Cost per ultrasonic sensor (VND)"],
              ["sensorNodeCost", "Cost per sensor node (VND)"],
              ["sensorsPerNode", "Sensors per node"],
              ["cameraCost", "Cost per camera (VND)"],
              ["slotsPerCamera", "Slots covered per camera"],
              ["computeCost", "Cost per edge compute (VND)"],
              ["camerasPerCompute", "Cameras per compute unit"],
              ["cablingPerSlot", "Cabling per slot (VND)"],
              ["labourHoursPerSensor", "Install hours per sensor"],
              ["labourHoursPerCamera", "Install hours per camera"],
              ["labourRate", "Labour rate (VND/hour)"],
            ] as [keyof typeof inputs, string][]
          ).map(([key, label]) => (
            <label key={key} className="flex items-center justify-between gap-2 text-xs">
              <span className="text-slate-600 dark:text-slate-300">{label}</span>
              <input
                type="number"
                step="any"
                className={`${inputClass} w-32 py-1 text-right text-xs`}
                value={inputs[key]}
                onChange={(e) => set(key, Number(e.target.value))}
              />
            </label>
          ))}
        </div>

        <div className="lg:col-span-2">
          <div className="mb-3 grid grid-cols-2 gap-3">
            <Kpi
              label={`Ultrasonic at ${inputs.slots} slots`}
              value={`${(pilot?.ultrasonic ?? 0).toLocaleString("vi-VN")} ₫`}
              hint={`${Math.round((pilot?.ultrasonic ?? 0) / Math.max(1, inputs.slots)).toLocaleString("vi-VN")} ₫ per slot`}
              tone="amber"
            />
            <Kpi
              label={`Camera at ${inputs.slots} slots`}
              value={`${(pilot?.camera ?? 0).toLocaleString("vi-VN")} ₫`}
              hint={`${Math.round((pilot?.camera ?? 0) / Math.max(1, inputs.slots)).toLocaleString("vi-VN")} ₫ per slot`}
              tone="sky"
            />
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={curve}>
                <CartesianGrid strokeDasharray="3 3" stroke={c.grid} />
                <XAxis dataKey="slots" tick={{ fill: c.tick, fontSize: 11 }} label={{ value: "slots", position: "insideBottom", offset: -2, fontSize: 11, fill: c.tick }} />
                <YAxis tick={{ fill: c.tick, fontSize: 11 }} tickFormatter={(v) => `${(Number(v) / 1e6).toFixed(0)}M`} />
                <Tooltip contentStyle={{ background: c.tooltipBg, borderColor: c.tooltipBorder, color: c.tooltipText }} labelStyle={{ color: c.tooltipText }} formatter={(v) => `${Number(v).toLocaleString("vi-VN")} ₫`} />
                <Legend formatter={(v) => <span style={{ color: c.tick }}>{v}</span>} />
                <Line dataKey="ultrasonic" name="Ultrasonic" stroke="#F59E0B" dot={false} strokeWidth={2} isAnimationActive={false} />
                <Line dataKey="camera" name="Camera + DL" stroke="#0EA5E9" dot={false} strokeWidth={2} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
            At 100 slots: ultrasonic {(hundred?.ultrasonic ?? 0).toLocaleString("vi-VN")} ₫,
            camera {(hundred?.camera ?? 0).toLocaleString("vi-VN")} ₫. The ultrasonic
            curve is close to linear in slot count; the camera curve steps once per
            camera and once per compute unit, which is why the two cross.
          </p>
        </div>
      </div>
    </Card>
  );
}
