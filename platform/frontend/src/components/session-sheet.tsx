"use client";

/**
 * Session detail drawer - doc 06 section 7.2.
 *
 * Lives here rather than in the sessions page because a Next.js `page.tsx` may
 * only export a default; a shared component exported alongside it fails the
 * build. It is also used from the vehicle and review views.
 */

import { fmtDateTime, fmtDuration, fmtFee, labelise } from "@/lib/format";
import { Sheet } from "@/components/ui";
import type { ParkingSession } from "@/lib/types";

export function SessionSheet({
  session,
  onClose,
}: {
  session: ParkingSession | null;
  onClose: () => void;
}) {
  return (
    <Sheet open={Boolean(session)} onClose={onClose} title={`Session ${session?.id ?? ""}`}>
      {session && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <ImagePanel
              label="Entry"
              imageRef={session.image_in_ref}
              cropRef={session.plate_crop_in_ref}
              plate={session.plate_in}
            />
            <ImagePanel
              label="Exit"
              imageRef={session.image_out_ref}
              cropRef={session.plate_crop_out_ref}
              plate={session.plate_out}
            />
          </div>

          {session.tag_plate && (
            <p className="text-center text-xs text-slate-500 dark:text-slate-400">
              Tag registered to <span className="font-mono">{session.tag_plate}</span> at entry
            </p>
          )}

          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <Detail term="Status" value={labelise(session.status)} />
            <Detail term="Class" value={labelise(session.vehicle_class)} />
            <Detail
              term="Card kind"
              value={session.card_kind === "registered" ? "Registered tag" : labelise(session.card_kind)}
            />
            <Detail term="Card" value={session.card_uid ?? "—"} />
            <Detail term="Entry gate" value={session.entry_gate ?? "—"} />
            <Detail term="Exit gate" value={session.exit_gate ?? "—"} />
            <Detail term="Entry" value={fmtDateTime(session.entry_ts)} />
            <Detail term="Exit" value={fmtDateTime(session.exit_ts)} />
            <Detail term="Duration" value={fmtDuration(session.duration_s)} />
            <Detail term="Fee" value={fmtFee(session.fee)} />
            <Detail term="Slot" value={session.slot_code ?? "—"} />
            <Detail term="Link confidence" value={session.link_confidence ?? "—"} />
            <Detail term="Type" value={labelise(session.vehicle_type)} />
            <Detail term="Colour" value={labelise(session.color_name)} />
            <Detail term="Plate confidence" value={session.plate_in_conf?.toFixed(3) ?? "—"} />
            <Detail term="Original OCR" value={session.plate_in_original ?? "—"} />
          </dl>

          {session.plate_in_original && session.plate_in !== session.plate_in_original && (
            <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
              An operator corrected this plate. The model originally read{" "}
              <strong>{session.plate_in_original}</strong>; the original is kept so the
              OCR error rate stays measurable.
            </p>
          )}
        </div>
      )}
    </Sheet>
  );
}

function Detail({ term, value }: { term: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">{term}</dt>
      <dd className="font-medium text-slate-800 dark:text-slate-100">{value}</dd>
    </div>
  );
}

function ImagePanel({
  label,
  imageRef,
  cropRef,
  plate,
}: {
  label: string;
  imageRef: string | null;
  cropRef: string | null;
  plate: string | null;
}) {
  const src = cropRef ?? imageRef;
  return (
    <div className="rounded-lg border border-slate-200 p-2 dark:border-slate-800">
      <p className="mb-1 text-xs uppercase text-slate-500 dark:text-slate-400">{label}</p>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={`${label} capture`} className="w-full rounded" />
      ) : (
        <div className="flex h-24 items-center justify-center rounded bg-slate-100 text-xs text-slate-400 dark:bg-slate-800">
          No image stored
        </div>
      )}
      <p className="mt-1 text-center font-mono text-sm">{plate ?? "—"}</p>
    </div>
  );
}
