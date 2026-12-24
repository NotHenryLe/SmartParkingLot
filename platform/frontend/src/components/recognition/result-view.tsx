"use client";

import clsx from "clsx";
import { useEffect, useState } from "react";

import { api, can, tokens } from "@/lib/api";
import { labelise } from "@/lib/format";
import { gateNote, subjectOf, vehicleTypeLabel } from "@/lib/recognition";
import type {
  FieldResult,
  PlateAnalysis,
  RecognitionField,
  RecognitionOut,
  VehicleAnalysis,
} from "@/lib/recognition-types";
import { Card, ColorSwatch, ErrorNote } from "@/components/ui";
import { FieldRow } from "./field-row";
import { LabelForm } from "./label-form";
import { PlateDisplay } from "./plate-display";
import { QualityList } from "./quality-list";
import { SendToGate } from "./send-to-gate";

/** The stored image as an object URL, revoked when the result changes or goes away. */
export function useImageUrl(path: string): { url: string | null; error: unknown } {
  const [state, setState] = useState<{ url: string | null; error: unknown }>({ url: null, error: null });
  useEffect(() => {
    let revoked = false;
    let objectUrl: string | null = null;
    setState({ url: null, error: null });
    api
      .blob(path)
      .then((blob) => {
        if (revoked) return;
        objectUrl = URL.createObjectURL(blob);
        setState({ url: objectUrl, error: null });
      })
      .catch((error) => {
        if (!revoked) setState({ url: null, error });
      });
    return () => {
      revoked = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path]);
  return state;
}

function findField(fields: FieldResult[], name: RecognitionField): FieldResult | undefined {
  return fields.find((f) => f.field === name);
}

function Box({
  box,
  tone,
  thick,
}: {
  box: [number, number, number, number];
  tone: "vehicle" | "plate";
  thick?: boolean;
}) {
  const [x1, y1, x2, y2] = box;
  return (
    <rect
      x={x1}
      y={y1}
      width={x2 - x1}
      height={y2 - y1}
      fill="none"
      stroke={tone === "vehicle" ? "#0ea5e9" : "#10b981"}
      strokeWidth={thick ? 4 : 2}
      vectorEffect="non-scaling-stroke"
    />
  );
}

export function ResultView({
  out,
  onChanged,
}: {
  out: RecognitionOut;
  /** A label was saved: the page puts the returned result in place. */
  onChanged: (out: RecognitionOut) => void;
}) {
  const subject = subjectOf(out);
  const start = subject.position ?? 0;
  const [selected, setSelected] = useState(start);
  const image = useImageUrl(out.image_url);
  const editable = can(tokens.user()?.role, "operator");

  // A different result starts at the vehicle it is about.
  useEffect(() => setSelected(start), [out.id, start]);

  const camera = out.origin === "camera";
  const note = gateNote(out);
  const nothingFound = out.vehicles.length === 0 && out.standalone.length === 0;
  const { image_width: width, image_height: height } = out.analysis;

  const judgement = out.vehicles[selected];
  const vehicle: VehicleAnalysis | undefined = judgement ? out.analysis.vehicles[judgement.index] : undefined;
  const mainPlate: PlateAnalysis | undefined =
    judgement?.plate && vehicle ? vehicle.plates[judgement.plate.index] : undefined;
  const standalone = out.vehicles.length === 0 ? out.standalone[0] : undefined;
  const standalonePlate = standalone ? out.analysis.standalone_plates[standalone.plate.index] : undefined;

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title={out.original_name ?? `Recognition ${out.id}`}
          action={
            <span className="text-xs text-slate-500 dark:text-slate-400">model set {out.model_set}</span>
          }
        >
          <div className="space-y-3">
            {note && <p className="text-sm text-slate-700 dark:text-slate-300">{note}</p>}
            {out.vehicles.length > 1 && (
              <div className="flex flex-wrap gap-1" role="tablist" aria-label="Vehicles">
                {out.vehicles.map((v, position) => {
                  const va = out.analysis.vehicles[v.index];
                  return (
                    <button
                      key={v.index}
                      role="tab"
                      aria-selected={position === selected}
                      onClick={() => setSelected(position)}
                      className={clsx(
                        "rounded-lg px-3 py-1 text-xs font-medium",
                        position === selected
                          ? "bg-sky-600 text-white"
                          : "bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700",
                      )}
                    >
                      Vehicle {position + 1} · {labelise(va.vehicle_class)}
                    </button>
                  );
                })}
              </div>
            )}

            <div className="relative overflow-hidden rounded-lg bg-slate-100 dark:bg-slate-800">
              {image.url ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={image.url} alt={`Recognition ${out.id}`} className="block h-auto w-full" />
              ) : (
                <div style={{ aspectRatio: `${width} / ${height}` }} className="w-full" />
              )}
              <svg
                viewBox={`0 0 ${width} ${height}`}
                className="absolute inset-0 h-full w-full"
                aria-hidden
              >
                {out.analysis.vehicles.map((va, i) => (
                  <g key={i}>
                    <Box box={va.box} tone="vehicle" thick={judgement?.index === i} />
                    {va.plates.map((pa, j) => (
                      <Box key={j} box={pa.box} tone="plate" thick={camera && pa === subject.plate} />
                    ))}
                  </g>
                ))}
                {out.analysis.standalone_plates.map((pa, i) => (
                  <Box key={i} box={pa.box} tone="plate" thick={camera && pa === subject.plate} />
                ))}
              </svg>
              {/* A photo that was not analysed found nothing because nothing looked. */}
              {nothingFound && out.model_set !== "none" && (
                <div className="absolute inset-x-0 top-0 bg-slate-900/70 px-3 py-2 text-center text-sm font-medium text-white">
                  No vehicle or plate found
                </div>
              )}
            </div>
            {image.error ? <ErrorNote error={image.error} /> : null}
            <p className="flex gap-3 text-xs text-slate-500 dark:text-slate-400">
              <span className="inline-flex items-center gap-1">
                <span className="inline-block h-2 w-3 border-2 border-sky-500" /> vehicle
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="inline-block h-2 w-3 border-2 border-emerald-500" /> plate
              </span>
            </p>
          </div>
        </Card>

        <div className="space-y-4">
          {judgement && vehicle && (
            <Card title={`Vehicle ${selected + 1}`}>
              <VehiclePanel
                fields={judgement.fields}
                vehicle={vehicle}
                plate={mainPlate}
              />
            </Card>
          )}
          {standalone && standalonePlate && (
            <Card title="Plate without a vehicle">
              <FieldRow field={standalone.field}>
                <PlateDisplay
                  display={standalonePlate.display}
                  lineType={standalonePlate.line_type}
                  bg={standalonePlate.bg_class}
                />
              </FieldRow>
            </Card>
          )}
          <Card title="Quality checks">
            <QualityList
              imageChecks={out.image_checks}
              vehicleChecks={judgement?.checks ?? []}
              plateChecks={(judgement?.plate ?? standalone?.plate)?.checks ?? []}
            />
          </Card>
        </div>
      </div>

      {/* Sending a camera's photo again would overwrite the event that makes repeats harmless. */}
      {editable && !camera && <SendToGate recognitionId={out.id} />}

      <Card title="Confirm or correct">
        <LabelForm
          key={`${out.id}-${out.label?.labelled_at ?? "none"}`}
          out={out}
          editable={editable}
          onSaved={onChanged}
        />
      </Card>
    </div>
  );
}

function VehiclePanel({
  fields,
  vehicle,
  plate,
}: {
  fields: FieldResult[];
  vehicle: VehicleAnalysis;
  plate: PlateAnalysis | undefined;
}) {
  const plateField = findField(fields, "plate");
  const classField = findField(fields, "vehicle_class");
  const typeField = findField(fields, "vehicle_type");
  const colorField = findField(fields, "color");

  return (
    <div>
      {plateField && (
        <FieldRow field={plateField}>
          {plate ? (
            <PlateDisplay display={plate.display} lineType={plate.line_type} bg={plate.bg_class} />
          ) : null}
        </FieldRow>
      )}
      {classField && (
        <FieldRow field={classField}>{vehicle.vehicle_class === "car" ? "Car" : "Motorbike"}</FieldRow>
      )}
      {vehicle.vehicle_class === "car" && typeField && (
        <div>
          <FieldRow field={typeField}>
            {typeField.value ? vehicleTypeLabel(vehicle.vehicle_type ?? "other") : null}
          </FieldRow>
          {vehicle.type_top3.length > 0 && (
            <ul className="mb-2 space-y-1 pl-20">
              {vehicle.type_top3.map((score) => (
                <li key={score.vehicle_type} className="flex items-center gap-2 text-xs">
                  <span className="w-28 shrink-0 text-slate-600 dark:text-slate-300">
                    {vehicleTypeLabel(score.vehicle_type)}
                  </span>
                  <span className="h-2 flex-1 rounded bg-slate-100 dark:bg-slate-800">
                    <span
                      className="block h-2 rounded bg-sky-500"
                      style={{ width: `${Math.round(score.p * 100)}%` }}
                    />
                  </span>
                  <span className="w-10 text-right tabular-nums text-slate-500 dark:text-slate-400">
                    {Math.round(score.p * 100)} %
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {colorField && (
        <FieldRow field={colorField}>
          <ColorSwatch hex={vehicle.color_hex} name={vehicle.color} />
        </FieldRow>
      )}
      <p className="pt-3 text-sm text-slate-700 dark:text-slate-300">
        <span className="mr-3 text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
          View
        </span>
        {labelise(vehicle.view)}{" "}
        <span className="text-xs tabular-nums text-slate-500 dark:text-slate-400">
          {Math.round(vehicle.view_conf * 100)} %
        </span>
      </p>
    </div>
  );
}
