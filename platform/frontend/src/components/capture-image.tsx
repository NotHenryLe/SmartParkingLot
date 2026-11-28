"use client";

import { useImageUrl } from "@/components/recognition/result-view";

function Frame({ label, src }: { label: string; src: string | null }) {
  return (
    <figure className="rounded-lg border border-slate-200 p-2 dark:border-slate-800">
      <figcaption className="mb-1 text-xs uppercase text-slate-500 dark:text-slate-400">{label}</figcaption>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={label} className="max-h-48 w-full rounded object-contain" />
      ) : (
        <div className="flex h-32 items-center justify-center rounded bg-slate-100 text-xs text-slate-400 dark:bg-slate-800">
          No image
        </div>
      )}
    </figure>
  );
}

/** An upload's capture: only the authenticated image endpoint serves it. */
function RecognitionCapture({ id, label }: { id: number; label: string }) {
  const image = useImageUrl(`/api/v1/recognitions/${id}/image`);
  return <Frame label={label} src={image.url} />;
}

/**
 * One capture of a session: from a recognition id (an upload, fetched with the
 * user's token), else from the `image_ref` URL a camera event stored, else "No image".
 */
export function CaptureImage({
  label,
  recognitionId,
  imageRef,
}: {
  label: string;
  recognitionId?: number | null;
  imageRef?: string | null;
}) {
  if (recognitionId != null) return <RecognitionCapture id={recognitionId} label={label} />;
  return <Frame label={label} src={imageRef ?? null} />;
}
