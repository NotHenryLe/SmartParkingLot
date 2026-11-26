"use client";

/**
 * Recognition - upload an image, see what the models read and how far to trust it,
 * confirm or correct it, and browse the stored results. Compare and Evaluate arrive
 * with the next task; their tabs hold the place.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useEffect, useState } from "react";

import { api, can, tokens } from "@/lib/api";
import type { RecognitionOut } from "@/lib/recognition-types";
import { Card, ErrorNote, Spinner } from "@/components/ui";
import { History } from "@/components/recognition/history";
import { ResultView } from "@/components/recognition/result-view";
import { UploadDrop } from "@/components/recognition/upload-drop";

const TABS = [
  { id: "analyze", label: "Analyze" },
  { id: "compare", label: "Compare" },
  { id: "evaluate", label: "Evaluate" },
] as const;
type TabId = (typeof TABS)[number]["id"];

export default function RecognitionPage() {
  const [tab, setTab] = useState<TabId>("analyze");

  // ?tab= is read once on mount: useSearchParams would need a Suspense boundary to build.
  useEffect(() => {
    const wanted = new URLSearchParams(window.location.search).get("tab");
    const found = TABS.find((t) => t.id === wanted);
    if (found) setTab(found.id);
  }, []);

  const choose = (id: TabId) => {
    setTab(id);
    const url = new URL(window.location.href);
    if (id === "analyze") url.searchParams.delete("tab");
    else url.searchParams.set("tab", id);
    window.history.replaceState(null, "", url);
  };

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Recognition</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Plate, class, body type and colour from one image, with how far each reading can be trusted.
        </p>
      </header>

      <div className="flex gap-1 border-b border-slate-200 dark:border-slate-800" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => choose(t.id)}
            className={clsx(
              "-mb-px border-b-2 px-4 py-2 text-sm font-medium",
              tab === t.id
                ? "border-sky-600 text-sky-700 dark:border-sky-400 dark:text-sky-300"
                : "border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "analyze" && <AnalyzeTab />}
      {tab === "compare" && <Placeholder name="Compare" />}
      {tab === "evaluate" && <Placeholder name="Evaluate" />}
    </div>
  );
}

function Placeholder({ name }: { name: string }) {
  return (
    <Card>
      <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">{name} is not built yet.</p>
    </Card>
  );
}

function AnalyzeTab() {
  const queryClient = useQueryClient();
  const canUpload = can(tokens.user()?.role, "operator");
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const result = useQuery({
    queryKey: ["recognition", selectedId],
    queryFn: ({ signal }) => api.get<RecognitionOut>(`/api/v1/recognitions/${selectedId}`, signal),
    enabled: selectedId !== null,
  });

  const put = (out: RecognitionOut) => {
    queryClient.setQueryData(["recognition", out.id], out);
    void queryClient.invalidateQueries({ queryKey: ["recognitions"] });
  };

  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("image", file);
      return api.upload<RecognitionOut>("/api/v1/recognitions", form);
    },
    onSuccess: (out) => {
      put(out);
      setSelectedId(out.id);
    },
  });

  return (
    <div className="space-y-4">
      {canUpload && <UploadDrop onFile={(file) => upload.mutate(file)} disabled={upload.isPending} />}
      {upload.isPending && <Spinner label="Analysing" />}
      {upload.error && <ErrorNote error={upload.error} />}

      {selectedId !== null && result.isLoading && <Spinner />}
      {selectedId !== null && result.error && <ErrorNote error={result.error} />}
      {result.data && selectedId !== null && <ResultView key={result.data.id} out={result.data} onChanged={put} />}

      <History selectedId={selectedId} onOpen={setSelectedId} />
    </div>
  );
}
