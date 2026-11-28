"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { api, can, qs, tokens } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { mainSubject } from "@/lib/recognition";
import type {
  AppearanceVerdict,
  CompareIn,
  CompareOut,
  PlateAnalysis,
  RecognitionOut,
  RecognitionSummary,
} from "@/lib/recognition-types";
import type { Page } from "@/lib/types";
import { Badge, Button, Card, ErrorNote, Spinner, inputClass } from "@/components/ui";
import { PlateDisplay } from "./plate-display";
import { useImageUrl } from "./result-view";
import { refusal } from "./upload-drop";

const APPEARANCE_TONE: Record<AppearanceVerdict, "green" | "amber" | "red" | "slate"> = {
  match: "green",
  uncertain: "amber",
  mismatch: "red",
  unknown: "slate",
};

function optionLabel(item: RecognitionSummary): string {
  return `#${item.id} · ${fmtDateTime(item.created_at)} · ${item.plate_display ?? "no plate"}`;
}

/** One side of the comparison: pick a recent recognition, or upload a new one into the slot. */
function Picker({
  label,
  value,
  onChange,
  items,
  canUpload,
}: {
  label: string;
  value: number | null;
  onChange: (id: number | null) => void;
  items: RecognitionSummary[];
  canUpload: boolean;
}) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [note, setNote] = useState<string | null>(null);

  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("image", file);
      return api.upload<RecognitionOut>("/api/v1/recognitions", form);
    },
    onSuccess: (out) => {
      queryClient.setQueryData(["recognition", out.id], out);
      void queryClient.invalidateQueries({ queryKey: ["recognitions"] });
      onChange(out.id);
    },
  });

  const take = (file: File | undefined) => {
    if (!file) return;
    const problem = refusal(file);
    setNote(problem);
    if (!problem) upload.mutate(file);
  };

  const listed = value === null || items.some((i) => i.id === value);

  return (
    <div className="space-y-2">
      <span className="block text-xs font-medium text-slate-600 dark:text-slate-300">{label}</span>
      <div className="flex gap-2">
        <select
          aria-label={label}
          className={inputClass}
          value={value ?? ""}
          onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">Choose a recognition</option>
          {!listed && <option value={value ?? ""}>{`#${value}`}</option>}
          {items.map((item) => (
            <option key={item.id} value={item.id}>
              {optionLabel(item)}
            </option>
          ))}
        </select>
        {canUpload && (
          <>
            <Button onClick={() => input.current?.click()} disabled={upload.isPending}>
              Upload
            </Button>
            <input
              ref={input}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="hidden"
              onChange={(e) => {
                take(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
          </>
        )}
      </div>
      {upload.isPending && <Spinner label="Analysing" />}
      {upload.error && <ErrorNote error={upload.error} />}
      {note && <p className="text-sm text-rose-700 dark:text-rose-300">{note}</p>}
    </div>
  );
}

function Picture({ id }: { id: number }) {
  const image = useImageUrl(`/api/v1/recognitions/${id}/image`);
  if (image.error) return <ErrorNote error={image.error} />;
  return (
    <div className="overflow-hidden rounded-lg bg-slate-100 dark:bg-slate-800">
      {image.url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={image.url} alt={`Recognition ${id}`} className="block h-auto w-full" />
      ) : (
        <div className="aspect-video w-full" />
      )}
    </div>
  );
}

function Agreement({ label, value }: { label: string; value: boolean | null }) {
  return (
    <li className="flex items-center justify-between py-2 text-sm">
      <span className="text-slate-600 dark:text-slate-300">{label}</span>
      {value === null ? (
        <span className="text-slate-400">n/a</span>
      ) : value ? (
        <span className="font-semibold text-emerald-600 dark:text-emerald-400" aria-label="agrees">
          ✓
        </span>
      ) : (
        <span className="font-semibold text-rose-600 dark:text-rose-400" aria-label="disagrees">
          ✗
        </span>
      )}
    </li>
  );
}

/** A side's main plate with its real line type and background, once its recognition is loaded. */
function SidePlate({ id, display }: { id: number; display: string | null }) {
  const recognition = useQuery({
    queryKey: ["recognition", id],
    queryFn: ({ signal }) => api.get<RecognitionOut>(`/api/v1/recognitions/${id}`, signal),
  });
  const out = recognition.data;
  const subject = out ? mainSubject(out) : null;
  let plate: PlateAnalysis | undefined;
  if (out && subject) {
    if (subject.kind === "vehicle") {
      const judgement = out.vehicles[0];
      plate = judgement?.plate ? out.analysis.vehicles[judgement.index].plates[judgement.plate.index] : undefined;
    } else {
      plate = out.analysis.standalone_plates[out.standalone[subject.index].plate.index];
    }
  }
  return <PlateDisplay display={plate?.display ?? display} lineType={plate?.line_type ?? null} bg={plate?.bg_class ?? "white"} />;
}

function Verdict({ result }: { result: CompareOut }) {
  const plate =
    result.plates_match === null ? (
      <Badge tone="slate">Not comparable</Badge>
    ) : result.plates_match ? (
      <Badge tone="green">Match</Badge>
    ) : (
      <Badge tone="red">Different</Badge>
    );
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        {[
          { key: "a", id: result.a, plate: result.plate_a },
          { key: "b", id: result.b, plate: result.plate_b },
        ].map((side) => (
          <div key={side.key} className="space-y-2">
            <Picture id={side.id} />
            <div className="text-center">
              <SidePlate id={side.id} display={side.plate} />
            </div>
          </div>
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <ul className="divide-y divide-slate-100 dark:divide-slate-800">
          <li className="flex items-center justify-between py-2 text-sm">
            <span className="text-slate-600 dark:text-slate-300">Plate</span>
            {plate}
          </li>
          <Agreement label="Class" value={result.class_agree} />
          <Agreement label="Body type" value={result.type_agree} />
          <Agreement label="Colour" value={result.color_compatible} />
        </ul>
        <div className="space-y-2 text-sm">
          <p className="flex items-center justify-between py-2">
            <span className="text-slate-600 dark:text-slate-300">Similarity</span>
            <span className="tabular-nums text-slate-900 dark:text-slate-100">
              {result.similarity === null ? "—" : result.similarity.toFixed(2)}
            </span>
          </p>
          <p className="flex items-center justify-between py-2">
            <span className="text-slate-600 dark:text-slate-300">Appearance</span>
            <Badge tone={APPEARANCE_TONE[result.appearance]}>{result.appearance}</Badge>
          </p>
        </div>
      </div>
      {result.exit_outcome && (
        <p className="rounded-lg bg-slate-50 px-3 py-2 text-sm font-medium text-slate-800 dark:bg-slate-800/60 dark:text-slate-100">
          {result.exit_outcome}
        </p>
      )}
      {result.reasons.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700 dark:text-slate-300">
          {result.reasons.map((reason, i) => (
            <li key={i}>{reason}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function CompareView() {
  const canUpload = can(tokens.user()?.role, "operator");
  const [a, setA] = useState<number | null>(null);
  const [b, setB] = useState<number | null>(null);

  const query = qs({ page: 1, page_size: 50 });
  const list = useQuery({
    queryKey: ["recognitions", query],
    queryFn: ({ signal }) => api.get<Page<RecognitionSummary>>(`/api/v1/recognitions${query}`, signal),
  });
  const items = list.data?.items ?? [];

  const comparison = useQuery({
    queryKey: ["recognition-compare", a, b],
    queryFn: () => api.post<CompareOut>("/api/v1/recognitions/compare", { a: a!, b: b! } satisfies CompareIn),
    enabled: a !== null && b !== null,
  });

  return (
    <div className="space-y-4">
      <Card title="Compare two recognitions">
        {list.error && <ErrorNote error={list.error} />}
        <div className="grid gap-4 md:grid-cols-2">
          <Picker label="A" value={a} onChange={setA} items={items} canUpload={canUpload} />
          <Picker label="B" value={b} onChange={setB} items={items} canUpload={canUpload} />
        </div>
      </Card>
      {a !== null && b !== null && (
        <Card title="Result">
          {comparison.isLoading && <Spinner label="Comparing" />}
          {comparison.error && <ErrorNote error={comparison.error} />}
          {comparison.data && <Verdict result={comparison.data} />}
        </Card>
      )}
    </div>
  );
}
