"use client";

/**
 * Recognition thresholds - the Recognition section of Settings.
 *
 * Admins edit the whole object and PUT it; operators read it; a viewer's GET is
 * refused (403) and gets a line saying who may see it. The form holds the
 * numbers as text, so a half-typed decimal ("0.") is not rewritten under the
 * cursor, and lib/recognition-settings.ts converts them on save.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { ApiError, api, can, tokens } from "@/lib/api";
import { Button, Card, ErrorNote, Field, Spinner, inputClass } from "@/components/ui";
import { type Draft, GROUPS, settingsBody, toDraft } from "@/lib/recognition-settings";
import type { RecognitionSettings } from "@/lib/recognition-types";

/** The validator's message from a 422: FastAPI sends a list of {msg}. */
function detailOf(error: unknown): unknown {
  if (!(error instanceof ApiError) || error.status !== 422) return error;
  try {
    const items = JSON.parse(error.message) as { msg?: string }[];
    const messages = items.map((item) => (item.msg ?? "").replace(/^Value error, /, ""));
    return new Error(messages.filter(Boolean).join("; ") || error.message);
  } catch {
    return error;
  }
}

export function RecognitionSettingsSection() {
  const queryClient = useQueryClient();
  const isAdmin = can(tokens.user()?.role, "admin");
  const settings = useQuery({
    queryKey: ["recognition-settings"],
    queryFn: ({ signal }) => api.get<RecognitionSettings>("/api/v1/settings/recognition", signal),
    retry: false,
  });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [motorbikeHold, setMotorbikeHold] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  // The form follows the server's copy: first load, and again after a save.
  useEffect(() => {
    if (!settings.data) return;
    setDraft(toDraft(settings.data));
    setMotorbikeHold(settings.data.motorbike_similarity_hold);
  }, [settings.data]);

  const forbidden = settings.error instanceof ApiError && settings.error.status === 403;

  const save = async () => {
    if (!draft) return;
    setError(null);
    setSaved(false);
    const result = settingsBody(draft, motorbikeHold);
    if ("error" in result) {
      setError(new Error(result.error));
      return;
    }
    setSaving(true);
    try {
      await api.put<RecognitionSettings>("/api/v1/settings/recognition", result.body);
      await queryClient.invalidateQueries({ queryKey: ["recognition-settings"] });
      setSaved(true);
    } catch (exc) {
      setError(detailOf(exc));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card title="Recognition">
      {forbidden ? (
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Visible to operators and administrators.
        </p>
      ) : settings.isLoading || (settings.data && !draft) ? (
        <Spinner />
      ) : settings.error ? (
        <ErrorNote error={settings.error} />
      ) : draft ? (
        <div className="space-y-4">
          {!isAdmin && (
            <p className="text-xs text-slate-500 dark:text-slate-400">Editable by administrators.</p>
          )}
          {GROUPS.map((group) => (
            <section key={group.title}>
              <h3 className="mb-2 text-xs font-semibold uppercase text-slate-500 dark:text-slate-400">
                {group.title}
                {group.note && <span className="ml-2 font-normal normal-case">{group.note}</span>}
              </h3>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {group.fields.map(({ key, label }) => (
                  <Field key={key} label={label}>
                    <input
                      type="number"
                      step="any"
                      inputMode="decimal"
                      className={`${inputClass} disabled:opacity-70`}
                      value={draft[key]}
                      disabled={!isAdmin}
                      onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                    />
                  </Field>
                ))}
              </div>
              {group.title === "Appearance" && (
                <div className="mt-3">
                  <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300">
                    <input
                      type="checkbox"
                      className="disabled:opacity-70"
                      checked={motorbikeHold}
                      disabled={!isAdmin}
                      onChange={(e) => setMotorbikeHold(e.target.checked)}
                    />
                    Hold motorbikes on low similarity
                  </label>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    Leave off until it has been measured on motorbike photos.
                  </p>
                </div>
              )}
            </section>
          ))}
          {isAdmin && (
            <div className="flex flex-wrap items-center gap-3 border-t border-slate-200 pt-3 dark:border-slate-800">
              <Button variant="primary" onClick={save} disabled={saving}>
                Save
              </Button>
              {saved && !error && (
                <span className="text-sm text-emerald-700 dark:text-emerald-400">Saved</span>
              )}
              {error ? <ErrorNote error={error} /> : null}
            </div>
          )}
        </div>
      ) : null}
    </Card>
  );
}
