"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import type { KeyboardEvent } from "react";

import { api } from "@/lib/api";
import { fmtDateTime, labelise } from "@/lib/format";
import { mainSubject, vehicleTypeLabel } from "@/lib/recognition";
import type {
  ColorName,
  PlateLineType,
  RecognitionLabelIn,
  RecognitionOut,
  VehicleClass,
  VehicleType,
} from "@/lib/recognition-types";
import { Badge, Button, ErrorNote, Field, inputClass } from "@/components/ui";

const CAR_TYPES: VehicleType[] = [
  "sedan",
  "suv_crossover",
  "hatchback",
  "pickup",
  "van_minibus",
  "truck",
  "other",
];

const COLORS: ColorName[] = [
  "white",
  "black",
  "silver",
  "grey",
  "red",
  "blue",
  "green",
  "yellow",
  "orange",
  "brown_beige",
  "other",
];

/** The type choices for a class: the car body types, and none for a motorbike. */
export function typeChoices(vehicleClass: VehicleClass | ""): VehicleType[] {
  return vehicleClass === "car" ? CAR_TYPES : [];
}

interface Draft {
  plate: string;
  lineType: PlateLineType | "";
  vehicleClass: VehicleClass | "";
  vehicleType: VehicleType | "";
  color: ColorName | "";
  unusable: boolean;
}

/** The form's starting point: the saved label, else what the model predicted for the selected subject. */
function initialDraft(out: RecognitionOut): Draft {
  const label = out.label;
  if (label) {
    return {
      plate: label.plate ?? "",
      lineType: label.line_type ?? "",
      vehicleClass: label.vehicle_class ?? "",
      vehicleType: label.vehicle_type ?? "",
      color: label.color ?? "",
      unusable: label.unusable,
    };
  }
  const subject = mainSubject(out);
  const judgement = subject?.kind === "vehicle" ? out.vehicles[0] : undefined;
  if (judgement) {
    const vehicle = out.analysis.vehicles[judgement.index];
    const plate = judgement.plate ? vehicle.plates[judgement.plate.index] : undefined;
    return {
      plate: plate?.display ?? "",
      lineType: plate?.line_type ?? "",
      vehicleClass: vehicle.vehicle_class,
      vehicleType: vehicle.vehicle_class === "car" ? (vehicle.vehicle_type ?? "") : "",
      color: vehicle.color,
      unusable: false,
    };
  }
  const standalone = subject?.kind === "plate" ? out.standalone[subject.index] : undefined;
  if (standalone) {
    const plate = out.analysis.standalone_plates[standalone.plate.index];
    return {
      plate: plate?.display ?? "",
      lineType: plate?.line_type ?? "",
      vehicleClass: "",
      vehicleType: "",
      color: "",
      unusable: false,
    };
  }
  return { plate: "", lineType: "", vehicleClass: "", vehicleType: "", color: "", unusable: false };
}

export function LabelForm({
  out,
  editable,
  onSaved,
}: {
  out: RecognitionOut;
  editable: boolean;
  onSaved: (out: RecognitionOut) => void;
}) {
  const [draft, setDraft] = useState<Draft>(() => initialDraft(out));

  const save = useMutation({
    mutationFn: (body: RecognitionLabelIn) =>
      api.patch<RecognitionOut>(`/api/v1/recognitions/${out.id}/label`, body),
    onSuccess: onSaved,
  });

  if (!editable) {
    return <ReadOnlyLabel out={out} />;
  }

  const patch = (change: Partial<Draft>) => setDraft((current) => ({ ...current, ...change }));

  const submit = () => {
    if (save.isPending) return;
    const body: RecognitionLabelIn = draft.unusable
      ? { unusable: true }
      : {
          unusable: false,
          plate: draft.plate.trim() || null,
          line_type: draft.plate.trim() ? draft.lineType || null : null,
          vehicle_class: draft.vehicleClass || null,
          vehicle_type: draft.vehicleClass === "car" ? draft.vehicleType || null : null,
          color: draft.color || null,
        };
    save.mutate(body);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
    const target = event.target as HTMLElement;
    // A text field submits on its own; a select or checkbox needs the nudge.
    if (event.key === "Enter" && target.tagName !== "BUTTON" && target.tagName !== "INPUT") {
      event.preventDefault();
      submit();
    }
  };

  const disabled = draft.unusable;
  const types = typeChoices(draft.vehicleClass);

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      onKeyDown={onKeyDown}
      className="space-y-3"
    >
      <p className="text-xs text-slate-500 dark:text-slate-400">
        Prefilled from the prediction. Correct what is wrong and confirm; press Enter to save.
      </p>
      {out.vehicles.length > 1 && (
        <p className="text-xs font-medium text-slate-600 dark:text-slate-300">
          This label describes Vehicle 1, the main subject.
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Plate">
          <input
            className={`${inputClass} font-mono tracking-widest`}
            value={draft.plate}
            disabled={disabled}
            onChange={(e) => patch({ plate: e.target.value.toUpperCase() })}
            placeholder="No plate"
          />
        </Field>
        <Field label="Plate lines">
          <select
            className={inputClass}
            value={draft.lineType}
            disabled={disabled}
            onChange={(e) => patch({ lineType: e.target.value as PlateLineType | "" })}
          >
            <option value="">Not set</option>
            <option value="single">Single line</option>
            <option value="double">Double line</option>
          </select>
        </Field>
        <Field label="Class">
          <select
            className={inputClass}
            value={draft.vehicleClass}
            disabled={disabled}
            onChange={(e) => {
              const vehicleClass = e.target.value as VehicleClass | "";
              patch({ vehicleClass, vehicleType: "" });
            }}
          >
            <option value="">Not set</option>
            <option value="car">Car</option>
            <option value="motorbike">Motorbike</option>
          </select>
        </Field>
        <Field label="Body type">
          <select
            className={inputClass}
            value={draft.vehicleType}
            disabled={disabled || types.length === 0}
            onChange={(e) => patch({ vehicleType: e.target.value as VehicleType | "" })}
          >
            <option value="">{draft.vehicleClass === "motorbike" ? "None for a motorbike" : "Not set"}</option>
            {types.map((type) => (
              <option key={type} value={type}>
                {vehicleTypeLabel(type)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Colour">
          <select
            className={inputClass}
            value={draft.color}
            disabled={disabled}
            onChange={(e) => patch({ color: e.target.value as ColorName | "" })}
          >
            <option value="">Not set</option>
            {COLORS.map((color) => (
              <option key={color} value={color}>
                {labelise(color)}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-200">
        <input
          type="checkbox"
          checked={draft.unusable}
          onChange={(e) => patch({ unusable: e.target.checked })}
        />
        Unusable image
      </label>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" disabled={save.isPending}>
          {out.label ? "Update label" : "Confirm"}
        </Button>
        {out.label && (
          <span className="text-xs text-slate-500 dark:text-slate-400">
            Labelled {fmtDateTime(out.label.labelled_at)}
            {out.label.labelled_by ? ` by ${out.label.labelled_by}` : ""}
          </span>
        )}
      </div>
      {save.error && <ErrorNote error={save.error} />}
    </form>
  );
}

function ReadOnlyLabel({ out }: { out: RecognitionOut }) {
  const label = out.label;
  if (!label) {
    return <p className="text-sm text-slate-500 dark:text-slate-400">Not labelled yet. Only operators can label.</p>;
  }
  if (label.unusable) {
    return <Badge tone="amber">Unusable image</Badge>;
  }
  const rows: [string, string][] = [
    ["Plate", label.plate ?? "—"],
    ["Plate lines", label.line_type ? labelise(label.line_type) : "—"],
    ["Class", label.vehicle_class ? labelise(label.vehicle_class) : "—"],
    ["Body type", label.vehicle_type ? vehicleTypeLabel(label.vehicle_type) : "—"],
    ["Colour", label.color ? labelise(label.color) : "—"],
  ];
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
      {rows.map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-slate-500 dark:text-slate-400">{name}</dt>
          <dd className="font-medium text-slate-900 dark:text-slate-100">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
