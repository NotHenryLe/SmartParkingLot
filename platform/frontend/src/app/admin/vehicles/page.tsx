"use client";

/** Vehicle registry - doc 06 section 7.4, FR-8.4. */

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, qs } from "@/lib/api";
import { fmtDateTime, fmtDuration, fmtFee, labelise } from "@/lib/format";
import {
  Badge,
  Button,
  Card,
  ColorSwatch,
  ErrorNote,
  Sheet,
  Spinner,
  Table,
  inputClass,
} from "@/components/ui";
import type { Page, ParkingSession, Vehicle } from "@/lib/types";

export default function VehiclesPage() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Vehicle | null>(null);

  const vehicles = useQuery({
    queryKey: ["vehicles", search, page],
    queryFn: () =>
      api.get<Page<Vehicle>>(`/api/v1/vehicles${qs({ q: search, page, page_size: 50 })}`),
  });

  const history = useQuery({
    queryKey: ["vehicle-sessions", selected?.id],
    queryFn: () =>
      api.get<Page<ParkingSession>>(`/api/v1/vehicles/${selected!.id}/sessions?page_size=100`),
    enabled: Boolean(selected),
  });

  const pages = Math.max(1, Math.ceil((vehicles.data?.total ?? 0) / 50));

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Vehicles</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            {vehicles.data?.total ?? 0} distinct plate(s) seen
          </p>
        </div>
        <input
          className={`${inputClass} max-w-xs`}
          placeholder="Search plate — any format"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
      </header>

      <Card>
        {vehicles.isLoading ? (
          <Spinner />
        ) : vehicles.error ? (
          <ErrorNote error={vehicles.error} />
        ) : (
          <>
            <Table
              empty={(vehicles.data?.items.length ?? 0) === 0}
              head={["Plate", "Type", "Colour", "Visits", "First seen", "Last seen", "Quality"]}
            >
              {(vehicles.data?.items ?? []).map((vehicle) => (
                <tr
                  key={vehicle.id}
                  onClick={() => setSelected(vehicle)}
                  className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/60"
                >
                  <td className="px-3 py-2 font-mono font-medium">{vehicle.plate_text}</td>
                  <td className="px-3 py-2">{labelise(vehicle.vehicle_type)}</td>
                  <td className="px-3 py-2">
                    <ColorSwatch hex={vehicle.color_hex} name={vehicle.color_name} />
                  </td>
                  <td className="px-3 py-2 tabular-nums">{vehicle.visit_count}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{fmtDateTime(vehicle.first_seen)}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{fmtDateTime(vehicle.last_seen)}</td>
                  <td className="px-3 py-2">
                    {vehicle.inconsistent ? (
                      <Badge tone="amber" title="Type or colour has differed between visits">
                        inconsistent
                      </Badge>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
            <div className="mt-3 flex items-center justify-between text-sm">
              <span className="text-slate-500 dark:text-slate-400">
                Page {page} of {pages}
              </span>
              <div className="flex gap-2">
                <Button size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  Previous
                </Button>
                <Button size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>

      <Sheet
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected?.plate_text ?? ""}
      >
        {selected && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 text-sm">
              <p>
                <span className="text-slate-500 dark:text-slate-400">Type</span>
                <br />
                {labelise(selected.vehicle_type)}
              </p>
              <p>
                <span className="text-slate-500 dark:text-slate-400">Colour</span>
                <br />
                <ColorSwatch hex={selected.color_hex} name={selected.color_name} />
              </p>
              <p>
                <span className="text-slate-500 dark:text-slate-400">Visits</span>
                <br />
                {selected.visit_count}
              </p>
              <p>
                <span className="text-slate-500 dark:text-slate-400">Normalised</span>
                <br />
                <span className="font-mono">{selected.plate_norm}</span>
              </p>
            </div>

            {selected.inconsistent && (
              <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
                The recorded type or colour has changed between visits. That is a
                data-quality signal, not necessarily an error — a silver car in
                evening light genuinely reads as grey.
              </p>
            )}

            <h3 className="text-sm font-semibold">Visit history</h3>
            {history.isLoading ? (
              <Spinner />
            ) : (
              <Table head={["Entry", "Exit", "Duration", "Fee", "Slot", "Status"]}>
                {(history.data?.items ?? []).map((row) => (
                  <tr key={row.id}>
                    <td className="px-3 py-1.5 whitespace-nowrap">{fmtDateTime(row.entry_ts)}</td>
                    <td className="px-3 py-1.5 whitespace-nowrap">{fmtDateTime(row.exit_ts)}</td>
                    <td className="px-3 py-1.5">{fmtDuration(row.duration_s)}</td>
                    <td className="px-3 py-1.5">{fmtFee(row.fee)}</td>
                    <td className="px-3 py-1.5">{row.slot_code ?? "—"}</td>
                    <td className="px-3 py-1.5">{labelise(row.status)}</td>
                  </tr>
                ))}
              </Table>
            )}
          </div>
        )}
      </Sheet>
    </div>
  );
}
