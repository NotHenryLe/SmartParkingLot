"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useState } from "react";

import { api, qs } from "@/lib/api";
import { fmtDateTime, labelise } from "@/lib/format";
import { levelTone, vehicleTypeLabel } from "@/lib/recognition";
import type { RecognitionSummary } from "@/lib/recognition-types";
import type { Page } from "@/lib/types";
import { Badge, Button, Card, ColorSwatch, ErrorNote, Spinner, Table, inputClass } from "@/components/ui";

const PAGE_SIZE = 20;

/** The stored recognitions, newest first; a click opens one. */
export function History({
  selectedId,
  onOpen,
}: {
  selectedId: number | null;
  onOpen: (id: number) => void;
}) {
  const [filters, setFilters] = useState({ origin: "upload", labelled: "", level: "", vehicle_class: "" });
  const [page, setPage] = useState(1);

  const query = qs({ ...filters, page, page_size: PAGE_SIZE });
  const list = useQuery({
    queryKey: ["recognitions", query],
    queryFn: ({ signal }) => api.get<Page<RecognitionSummary>>(`/api/v1/recognitions${query}`, signal),
  });

  const update = (key: keyof typeof filters, value: string) => {
    setFilters((current) => ({ ...current, [key]: value }));
    setPage(1);
  };

  const items = list.data?.items ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.total ?? 0) / PAGE_SIZE));
  const camera = filters.origin === "camera";
  const head = ["Time", ...(camera ? ["Gate"] : []), "Plate", "Class / type", "Colour", "Level", "Label"];

  return (
    <Card
      title="History"
      action={
        <div className="flex flex-wrap gap-2">
          <select
            aria-label="Photos from"
            className={clsx(inputClass, "w-auto py-1")}
            value={filters.origin}
            onChange={(e) => update("origin", e.target.value)}
          >
            <option value="upload">Uploads</option>
            <option value="camera">Gate cameras</option>
          </select>
          <select
            aria-label="Labelled"
            className={clsx(inputClass, "w-auto py-1")}
            value={filters.labelled}
            onChange={(e) => update("labelled", e.target.value)}
          >
            <option value="">Labelled: any</option>
            <option value="true">Labelled</option>
            <option value="false">Not labelled</option>
          </select>
          <select
            aria-label="Plate level"
            className={clsx(inputClass, "w-auto py-1")}
            value={filters.level}
            onChange={(e) => update("level", e.target.value)}
          >
            <option value="">Level: any</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
          <select
            aria-label="Class"
            className={clsx(inputClass, "w-auto py-1")}
            value={filters.vehicle_class}
            onChange={(e) => update("vehicle_class", e.target.value)}
          >
            <option value="">Class: any</option>
            <option value="car">Car</option>
            <option value="motorbike">Motorbike</option>
          </select>
        </div>
      }
    >
      {list.isLoading ? (
        <Spinner />
      ) : list.error ? (
        <ErrorNote error={list.error} />
      ) : (
        <>
          <Table head={head} empty={items.length === 0}>
            {items.map((item) => (
              <tr
                key={item.id}
                onClick={() => onOpen(item.id)}
                className={clsx(
                  "cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/60",
                  item.id === selectedId && "bg-sky-50 dark:bg-sky-950/40",
                )}
              >
                <td className="whitespace-nowrap px-3 py-2">{fmtDateTime(item.created_at)}</td>
                {camera && <td className="whitespace-nowrap px-3 py-2">{item.gate_id ?? "—"}</td>}
                <td className="px-3 py-2 font-mono">{item.plate_display ?? "—"}</td>
                <td className="px-3 py-2">
                  {item.vehicle_class ? labelise(item.vehicle_class) : "—"}
                  {item.vehicle_type ? ` · ${vehicleTypeLabel(item.vehicle_type)}` : ""}
                </td>
                <td className="px-3 py-2">
                  <ColorSwatch name={item.color} />
                </td>
                <td className="px-3 py-2">
                  {item.model_set === "none" ? (
                    <Badge tone="slate">not analysed</Badge>
                  ) : item.plate_level ? (
                    <Badge tone={levelTone(item.plate_level)}>{item.plate_level}</Badge>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="px-3 py-2">
                  {item.unusable ? (
                    <Badge tone="amber">unusable</Badge>
                  ) : item.labelled ? (
                    <Badge tone="green">labelled</Badge>
                  ) : null}
                </td>
              </tr>
            ))}
          </Table>
          <div className="mt-3 flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>
              {list.data?.total ?? 0} result(s) · page {page} of {pages}
            </span>
            <span className="flex gap-2">
              <Button size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                Previous
              </Button>
              <Button size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                Next
              </Button>
            </span>
          </div>
        </>
      )}
    </Card>
  );
}
