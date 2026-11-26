"use client";

import clsx from "clsx";
import { useCallback, useEffect, useRef, useState } from "react";

const ACCEPTED = ["image/jpeg", "image/png", "image/webp"];
const MAX_BYTES = 15 * 1024 * 1024;

/** Why a file is refused before any request, or null when it may be sent. */
export function refusal(file: File): string | null {
  if (!ACCEPTED.includes(file.type)) return "Only JPEG, PNG and WebP images are accepted.";
  if (file.size > MAX_BYTES) return "The image is over 15 MB.";
  return null;
}

/** Drag and drop, paste (while this is mounted) and a file picker, for one image. */
export function UploadDrop({
  onFile,
  disabled,
}: {
  onFile: (file: File) => void;
  disabled?: boolean;
}) {
  const [over, setOver] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const take = useCallback(
    (file: File | null | undefined) => {
      if (!file || disabled) return;
      const problem = refusal(file);
      setNote(problem);
      if (!problem) onFile(file);
    },
    [onFile, disabled],
  );

  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      const file = Array.from(event.clipboardData?.files ?? []).find((f) => f.type.startsWith("image/"));
      if (file) {
        event.preventDefault();
        take(file);
      }
    };
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
  }, [take]);

  return (
    <div className="space-y-2">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          take(e.dataTransfer.files[0]);
        }}
        onClick={() => input.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === " ") {
            e.preventDefault();
            input.current?.click();
          }
        }}
        className={clsx(
          "flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-10 text-center text-sm",
          over
            ? "border-sky-500 bg-sky-50 dark:bg-sky-950/40"
            : "border-slate-300 bg-slate-50 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:hover:bg-slate-800",
          disabled && "pointer-events-none opacity-50",
        )}
      >
        <p className="font-medium text-slate-700 dark:text-slate-200">
          Drop an image here, paste one, or click to pick a file
        </p>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">JPEG, PNG or WebP, up to 15 MB</p>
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
      </div>
      {note && (
        <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-950/40 dark:text-rose-300">
          {note}
        </p>
      )}
    </div>
  );
}
