"use client";

/**
 * Zone and slot calibration editor - doc 06 section 7.5, FR-5.2, FR-8.5.
 *
 * Polygons are drawn over a live camera frame and stored in NORMALISED image
 * coordinates (0..1), so swapping a camera or changing resolution does not
 * invalidate every calibration. Saving publishes a retained zone-config message
 * and the node reloads without restarting - adding slot 11 is drawing a shape,
 * never a code change (NFR-10).
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";

import { api, can, tokens } from "@/lib/api";
import {
  type PositionRow,
  parsePosition,
  previewViewBox,
  rowsFrom,
  svgPoints,
} from "@/lib/plan-position";
import { Badge, Button, Card, ErrorNote, Field, Spinner, StateDot, inputClass } from "@/components/ui";
import type { LotMap, Node, Slot, VehicleClass, Zone } from "@/lib/types";

const CLASS_LABEL: Record<VehicleClass, string> = { motorbike: "Motorbike", car: "Car" };

type Point = [number, number];

export default function ZonesPage() {
  const queryClient = useQueryClient();
  const user = tokens.user();
  const editable = can(user?.role, "operator");

  const zones = useQuery({ queryKey: ["zones"], queryFn: () => api.get<Zone[]>("/api/v1/zones") });
  const nodes = useQuery({ queryKey: ["nodes"], queryFn: () => api.get<Node[]>("/api/v1/nodes") });

  const [zoneId, setZoneId] = useState<number | null>(null);
  const activeZone = zones.data?.find((z) => z.id === zoneId) ?? zones.data?.[0] ?? null;

  const slots = useQuery({
    queryKey: ["slots", activeZone?.id],
    queryFn: () => api.get<Slot[]>(`/api/v1/slots?zone_id=${activeZone!.id}`),
    enabled: Boolean(activeZone),
  });

  // The plan-position preview draws the zone's other bays (spec 2026-10-01
  // section 7).
  const lotMap = useQuery({
    queryKey: ["lot-map"],
    queryFn: () => api.get<LotMap>("/api/v1/lot-map"),
  });

  const [draft, setDraft] = useState<Point[]>([]);
  const [selectedSlot, setSelectedSlot] = useState<number | null>(null);
  const [newCode, setNewCode] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [frameKey, setFrameKey] = useState(0);
  const svgRef = useRef<SVGSVGElement>(null);
  const [newZone, setNewZone] = useState<{ name: string; accepts: VehicleClass }>({
    name: "",
    accepts: "motorbike",
  });
  const [position, setPosition] = useState<PositionRow[]>(rowsFrom(null));

  const selected = slots.data?.find((slot) => slot.id === selectedSlot) ?? null;
  // The rows follow the selected slot's saved position; serialised, so a
  // refetch that returns the same polygon does not wipe what is being typed.
  const savedPosition = JSON.stringify(selected?.map_polygon ?? null);
  useEffect(() => {
    setPosition(rowsFrom(JSON.parse(savedPosition) as Point[] | null));
  }, [selectedSlot, savedPosition]);

  const framePath = useMemo(
    () => (activeZone ? `/api/v1/zones/${activeZone.id}/frame?k=${frameKey}` : null),
    [activeZone, frameKey],
  );

  // The frame endpoint needs a bearer token, so it is fetched into an object URL
  // rather than being an <img src> the browser would request unauthenticated.
  const frame = useQuery({
    queryKey: ["zone-frame", activeZone?.id, frameKey],
    enabled: Boolean(framePath),
    queryFn: async () => URL.createObjectURL(await api.blob(framePath!)),
  });

  const toNormalised = (event: React.MouseEvent<SVGSVGElement>): Point => {
    const rect = svgRef.current!.getBoundingClientRect();
    return [
      Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)),
      Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)),
    ];
  };

  const savePolygon = async () => {
    if (draft.length < 3) {
      setStatus("A polygon needs at least three points.");
      return;
    }
    try {
      if (selectedSlot) {
        await api.patch(`/api/v1/slots/${selectedSlot}`, { polygon: draft });
        setStatus(`Polygon saved. The zone config was republished — the node reloads without restarting.`);
      } else {
        if (!newCode.trim()) {
          setStatus("Give the new slot a code first (for example A6).");
          return;
        }
        await api.post("/api/v1/slots", {
          zone_id: activeZone!.id,
          code: newCode.trim().toUpperCase(),
          polygon: draft,
          primary_source: "ultrasonic",
        });
        setStatus(`Slot ${newCode.toUpperCase()} created with its polygon.`);
        setNewCode("");
      }
      setDraft([]);
      setSelectedSlot(null);
      await queryClient.invalidateQueries({ queryKey: ["slots"] });
    } catch (exc) {
      setStatus(exc instanceof Error ? exc.message : "Save failed");
    }
  };

  const patchSlot = async (slotId: number, body: Record<string, unknown>) => {
    await api.patch(`/api/v1/slots/${slotId}`, body);
    await queryClient.invalidateQueries({ queryKey: ["slots"] });
    setStatus("Saved and pushed to the node.");
  };

  const changeClass = async (accepts: VehicleClass) => {
    if (!activeZone) return;
    try {
      await api.patch(`/api/v1/zones/${activeZone.id}`, { accepts });
      await queryClient.invalidateQueries({ queryKey: ["zones"] });
      await queryClient.invalidateQueries({ queryKey: ["slots"] });
      setStatus(`Zone ${activeZone.name} now takes: ${CLASS_LABEL[accepts]}.`);
    } catch (exc) {
      setStatus(exc instanceof Error ? exc.message : "Save failed");
    }
  };

  const createZone = async () => {
    const name = newZone.name.trim();
    if (!name) {
      setStatus("Give the new zone a name first.");
      return;
    }
    try {
      const created = await api.post<Zone>("/api/v1/zones", { name, accepts: newZone.accepts });
      await queryClient.invalidateQueries({ queryKey: ["zones"] });
      setZoneId(created.id);
      setNewZone({ name: "", accepts: newZone.accepts });
      setStatus(`Zone ${created.name} created.`);
    } catch (exc) {
      setStatus(exc instanceof Error ? exc.message : "Create failed");
    }
  };

  const savePosition = async (polygon: Point[] | null) => {
    if (!selected) return;
    try {
      await api.patch(`/api/v1/slots/${selected.id}`, { map_polygon: polygon });
      await queryClient.invalidateQueries({ queryKey: ["slots"] });
      await queryClient.invalidateQueries({ queryKey: ["lot-map"] });
      setStatus(
        polygon
          ? `${selected.code} placed on the lot plan.`
          : `${selected.code} taken off the lot plan.`,
      );
    } catch (exc) {
      setStatus(exc instanceof Error ? exc.message : "Save failed");
    }
  };

  if (zones.isLoading) return <Spinner />;
  if (zones.error) return <ErrorNote error={zones.error} />;

  const activeSlots = (slots.data ?? []).filter((slot) => slot.is_active).length;
  const parsed = parsePosition(position);
  const neighbours = (lotMap.data?.slots ?? [])
    .filter(
      (slot) =>
        slot.zone_id === activeZone?.id && slot.id !== selected?.id && slot.map_polygon,
    )
    .map((slot) => slot.map_polygon as Point[]);
  const viewBox = previewViewBox(parsed.ok ? [...neighbours, parsed.polygon] : neighbours);

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">
            Zones &amp; calibration
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Click to add points, double-click to close the shape. Coordinates are
            normalised, so they survive a camera swap.
          </p>
        </div>
        <div className="flex gap-2">
          <select
            className={inputClass}
            value={activeZone?.id ?? ""}
            onChange={(e) => setZoneId(Number(e.target.value))}
          >
            {(zones.data ?? []).map((zone) => (
              <option key={zone.id} value={zone.id}>
                {zone.name} ({zone.slot_count} slots)
              </option>
            ))}
          </select>
          <Button onClick={() => setFrameKey((k) => k + 1)}>Refresh frame</Button>
        </div>
      </header>

      {status && (
        <p className="rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-800 dark:bg-sky-950/40 dark:text-sky-300">
          {status}
        </p>
      )}

      {frame.error && (
        <ErrorNote error={`Could not load the calibration frame: ${frame.error.message}`} />
      )}

      <Card title="Zone">
        <div className="flex flex-wrap items-end gap-4">
          {activeZone && (
            <Field
              label={`Vehicle class of ${activeZone.name}`}
              hint={
                activeSlots > 0
                  ? `This zone has ${activeSlots} active slot${activeSlots === 1 ? "" : "s"}, so its class cannot change.`
                  : undefined
              }
            >
              <select
                className={inputClass}
                value={activeZone.accepts}
                disabled={!editable || activeSlots > 0}
                onChange={(e) => void changeClass(e.target.value as VehicleClass)}
              >
                <option value="motorbike">{CLASS_LABEL.motorbike}</option>
                <option value="car">{CLASS_LABEL.car}</option>
              </select>
            </Field>
          )}
          {editable && (
            <div className="ml-auto flex flex-wrap items-end gap-2">
              <Field label="New zone">
                <input
                  className={inputClass}
                  placeholder="M6"
                  value={newZone.name}
                  onChange={(e) => setNewZone({ ...newZone, name: e.target.value })}
                />
              </Field>
              <Field label="Its class">
                <select
                  className={inputClass}
                  value={newZone.accepts}
                  onChange={(e) =>
                    setNewZone({ ...newZone, accepts: e.target.value as VehicleClass })
                  }
                >
                  <option value="motorbike">{CLASS_LABEL.motorbike}</option>
                  <option value="car">{CLASS_LABEL.car}</option>
                </select>
              </Field>
              <Button onClick={() => void createZone()}>Create zone</Button>
            </div>
          )}
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" title="Calibration canvas">
          <div className="relative overflow-hidden rounded-lg bg-slate-900">
            {frame.isLoading && <Spinner label="Loading frame" />}
            <svg
              ref={svgRef}
              viewBox="0 0 1000 562"
              className="w-full cursor-crosshair select-none"
              onClick={(event) => {
                if (!editable) return;
                setDraft((current) => [...current, toNormalised(event)]);
              }}
              onDoubleClick={() => {
                if (draft.length >= 3) void savePolygon();
              }}
            >
              {frame.data && (
                <image href={frame.data} x={0} y={0} width={1000} height={562} preserveAspectRatio="none" />
              )}

              {(slots.data ?? [])
                .filter((slot) => slot.polygon && slot.polygon.length >= 3)
                .map((slot) => {
                  const points = slot.polygon!.map(([x, y]) => `${x * 1000},${y * 562}`).join(" ");
                  const cx = (slot.polygon!.reduce((s, [x]) => s + x, 0) / slot.polygon!.length) * 1000;
                  const cy = (slot.polygon!.reduce((s, [, y]) => s + y, 0) / slot.polygon!.length) * 562;
                  // The translucent fill is the current fill_ratio, so the
                  // operator sees at a glance whether the polygon is well placed.
                  const ratio = slot.fill_ratio ?? 0;
                  return (
                    <g key={slot.id} onClick={(e) => { e.stopPropagation(); setSelectedSlot(slot.id); setDraft([]); }}>
                      <polygon
                        points={points}
                        fill={
                          slot.state === "occupied"
                            ? `rgba(239,68,68,${0.15 + 0.5 * ratio})`
                            : slot.state === "free"
                              ? "rgba(34,197,94,0.22)"
                              : "rgba(100,116,139,0.3)"
                        }
                        stroke={selectedSlot === slot.id ? "#38BDF8" : "rgba(226,232,240,0.8)"}
                        strokeWidth={selectedSlot === slot.id ? 4 : 2}
                        className="cursor-pointer"
                      />
                      <text x={cx} y={cy} textAnchor="middle" dominantBaseline="middle"
                        className="fill-white text-[20px] font-bold">
                        {slot.code}
                      </text>
                      <text x={cx} y={cy + 22} textAnchor="middle"
                        className="fill-white/70 text-[13px]">
                        {ratio ? ratio.toFixed(2) : ""}
                      </text>
                    </g>
                  );
                })}

              {draft.length > 0 && (
                <>
                  <polygon
                    points={draft.map(([x, y]) => `${x * 1000},${y * 562}`).join(" ")}
                    fill="rgba(56,189,248,0.25)"
                    stroke="#38BDF8"
                    strokeWidth={3}
                    strokeDasharray="8 4"
                  />
                  {draft.map(([x, y], index) => (
                    <circle key={index} cx={x * 1000} cy={y * 562} r={6} fill="#38BDF8" />
                  ))}
                </>
              )}
            </svg>
          </div>

          {editable && (
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <Field label={selectedSlot ? "Editing existing slot" : "New slot code"}>
                <input
                  className={inputClass}
                  placeholder="A6"
                  value={selectedSlot ? (slots.data?.find((s) => s.id === selectedSlot)?.code ?? "") : newCode}
                  onChange={(e) => setNewCode(e.target.value)}
                  disabled={Boolean(selectedSlot)}
                />
              </Field>
              <Button variant="primary" onClick={savePolygon} disabled={draft.length < 3}>
                Save polygon ({draft.length} points)
              </Button>
              <Button onClick={() => setDraft([])} disabled={draft.length === 0}>
                Clear draft
              </Button>
              <Button onClick={() => { setSelectedSlot(null); setDraft([]); }}>
                Deselect
              </Button>
            </div>
          )}
        </Card>

        <Card title="Slots in this zone">
          {slots.isLoading ? (
            <Spinner />
          ) : (
            <ul className="space-y-2">
              {(slots.data ?? []).map((slot) => (
                <li
                  key={slot.id}
                  className={[
                    "rounded-lg border p-2.5",
                    selectedSlot === slot.id
                      ? "border-sky-400 bg-sky-50 dark:bg-sky-950/40"
                      : "border-slate-200 dark:border-slate-800",
                  ].join(" ")}
                >
                  <div className="flex items-center justify-between">
                    <button
                      className="flex items-center gap-2 text-sm font-semibold"
                      onClick={() => { setSelectedSlot(slot.id); setDraft([]); }}
                    >
                      <StateDot state={slot.state} />
                      {slot.code}
                    </button>
                    <div className="flex gap-1">
                      {!slot.polygon && <Badge tone="amber">no polygon</Badge>}
                      {slot.disagree && <Badge tone="amber">disagree</Badge>}
                    </div>
                  </div>

                  <div className="mt-2 grid grid-cols-2 gap-2">
                    <label className="text-xs">
                      <span className="mb-0.5 block text-slate-500 dark:text-slate-400">Primary source</span>
                      <select
                        className={`${inputClass} py-1 text-xs`}
                        value={slot.primary_source}
                        disabled={!editable}
                        onChange={(e) => patchSlot(slot.id, { primary_source: e.target.value })}
                      >
                        <option value="camera">camera</option>
                        <option value="ultrasonic">ultrasonic</option>
                      </select>
                    </label>
                    <label className="text-xs">
                      <span className="mb-0.5 block text-slate-500 dark:text-slate-400">Sonar index</span>
                      <input
                        type="number"
                        min={0}
                        className={`${inputClass} py-1 text-xs`}
                        defaultValue={slot.sonar_index ?? ""}
                        disabled={!editable}
                        onBlur={(e) =>
                          patchSlot(slot.id, {
                            sonar_index: e.target.value === "" ? null : Number(e.target.value),
                          })
                        }
                      />
                    </label>
                    <label className="col-span-2 text-xs">
                      <span className="mb-0.5 block text-slate-500 dark:text-slate-400">Sonar node</span>
                      <select
                        className={`${inputClass} py-1 text-xs`}
                        value={slot.sonar_node_id ?? ""}
                        disabled={!editable}
                        onChange={(e) =>
                          patchSlot(slot.id, { sonar_node_id: e.target.value || null })
                        }
                      >
                        <option value="">— none —</option>
                        {(nodes.data ?? [])
                          .filter((node) => node.kind === "sonar")
                          .map((node) => (
                            <option key={node.id} value={node.id}>{node.id}</option>
                          ))}
                      </select>
                    </label>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {selected && (
        <Card title={`Plan position · ${selected.code}`}>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-2">
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Four corners in metres on the lot plan: x grows east, z grows north.
              </p>
              {position.map((row, index) => (
                <div key={index} className="flex items-center gap-2">
                  <span className="w-14 text-xs text-slate-500 dark:text-slate-400">Point {index + 1}</span>
                  <input
                    type="number"
                    step="0.1"
                    aria-label={`Point ${index + 1} x`}
                    placeholder="x"
                    className={`${inputClass} py-1 text-xs`}
                    value={row.x}
                    disabled={!editable}
                    onChange={(e) =>
                      setPosition(
                        position.map((cell, i) => (i === index ? { ...cell, x: e.target.value } : cell)),
                      )
                    }
                  />
                  <input
                    type="number"
                    step="0.1"
                    aria-label={`Point ${index + 1} z`}
                    placeholder="z"
                    className={`${inputClass} py-1 text-xs`}
                    value={row.z}
                    disabled={!editable}
                    onChange={(e) =>
                      setPosition(
                        position.map((cell, i) => (i === index ? { ...cell, z: e.target.value } : cell)),
                      )
                    }
                  />
                </div>
              ))}
              {editable && (
                <div className="flex gap-2 pt-1">
                  <Button
                    variant="primary"
                    onClick={() => {
                      if (!parsed.ok) {
                        setStatus(parsed.error);
                        return;
                      }
                      void savePosition(parsed.polygon);
                    }}
                  >
                    Save position
                  </Button>
                  <Button onClick={() => void savePosition(null)} disabled={!selected.map_polygon}>
                    Take off the plan
                  </Button>
                </div>
              )}
            </div>
            <div className="rounded-lg bg-slate-50 p-2 dark:bg-slate-900">
              {viewBox ? (
                <svg viewBox={viewBox} className="h-48 w-full">
                  {neighbours.map((polygon, index) => (
                    <polygon
                      key={index}
                      points={svgPoints(polygon)}
                      fill="rgba(100,116,139,0.25)"
                      stroke="rgba(100,116,139,0.8)"
                      strokeWidth={1}
                      vectorEffect="non-scaling-stroke"
                    />
                  ))}
                  {parsed.ok && (
                    <polygon
                      points={svgPoints(parsed.polygon)}
                      fill="rgba(56,189,248,0.35)"
                      stroke="#0EA5E9"
                      strokeWidth={2}
                      vectorEffect="non-scaling-stroke"
                    />
                  )}
                </svg>
              ) : (
                <p className="text-xs text-slate-500 dark:text-slate-400">Nothing to preview yet.</p>
              )}
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
