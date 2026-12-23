"use client";

import { useState } from "react";

import { useImageUrl } from "@/components/recognition/result-view";

function Frame({ label, src, fallback }: { label: string; src: string | null; fallback?: string }) {
  // A camera's stored URL may point at a photo that has been deleted since.
  const [failed, setFailed] = useState<string | null>(null);
  return (
    <figure className="rounded-lg border border-slate-200 p-2 dark:border-slate-800">
      <figcaption className="mb-1 text-xs uppercase text-slate-500 dark:text-slate-400">{label}</figcaption>
      {src && src !== failed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={src}
          alt={label}
          className="max-h-48 w-full rounded object-contain"
          onError={() => setFailed(src)}
        />
      ) : (
        <div className="flex h-32 flex-col items-center justify-center gap-1 rounded bg-slate-100 text-xs text-slate-400 dark:bg-slate-800">
          No image
          {fallback && (
            <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{fallback}</span>
          )}
        </div>
      )}
    </figure>
  );
}

/** An upload's capture: only the authenticated image endpoint serves it. */
function RecognitionCapture({ id, ...frame }: { id: number; label: string; fallback?: string }) {
  const image = useImageUrl(`/api/v1/recognitions/${id}/image`);
  return <Frame {...frame} src={image.url} />;
}

/**
 * One capture of a session: from a recognition id (an upload, fetched with the
 * user's token), else from the `image_ref` URL a camera event stored, else "No image",
 * with `fallback` under it: what is known of the vehicle in words.
 */
export function CaptureImage({
  label,
  recognitionId,
  imageRef,
  fallback,
}: {
  label: string;
  recognitionId?: number | null;
  imageRef?: string | null;
  fallback?: string;
}) {
  if (recognitionId != null) {
    return <RecognitionCapture id={recognitionId} label={label} fallback={fallback} />;
  }
  return <Frame label={label} src={imageRef ?? null} fallback={fallback} />;
}
