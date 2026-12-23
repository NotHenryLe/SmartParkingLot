"use client";

/**
 * Recognition thresholds - the Recognition section of Settings.
 *
 * Admins edit the whole object and PUT it; operators read it; a viewer's GET is
 * refused (403) and gets a line saying who may see it. The form holds the
 * numbers as text, so a half-typed decimal ("0.") is not rewritten under the
 * cursor, and converts them on save.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { ApiError, api, can, tokens } from "@/lib/api";
import { Button, Card, ErrorNote, Field, Spinner, inputClass } from "@/components/ui";
import type { RecognitionSettings } from "@/lib/recognition-types";

/** The numeric thresholds; the motorbike switch has no field here yet. */
type Key = Exclude<keyof RecognitionSettings, "motorbike_similarity_hold">;
type Draft = Record<Key, string>;

const GROUPS: { title: string; note?: string; fields: { key: Key; label: string }[] }[] = [
  {
    title: "Levels",
    fields: [
      { key: "plate_read", label: "Plate read" },
      { key: "plate_high", label: "Plate high" },
      { key: "class_read", label: "Class read" },
      { key: "class_high", label: "Class high" },
      { key: "type_read", label: "Type read" },
      { key: "type_high", label: "Type high" },
      { key: "color_read", label: "Color read" },
      { key: "color_high", label: "Color high" },
    ],
  },
  {
    title: "Plate quality",
    fields: [
      { key: "plate_width_warn_px", label: "Plate width warn (px)" },
      { key: "plate_width_fail_px", label: "Plate width fail (px)" },
      { key: "sharpness_warn", label: "Sharpness warn" },
      { key: "sharpness_fail", label: "Sharpness fail" },
      { key: "dark_warn", label: "Dark warn" },
      { key: "dark_fail", label: "Dark fail" },
      { key: "overexposed_warn", label: "Overexposed warn" },
      { key: "overexposed_fail", label: "Overexposed fail" },
      { key: "tilt_warn_deg", label: "Tilt warn (deg)" },
      { key: "tilt_fail_deg", label: "Tilt fail (deg)" },
      { key: "tilt_fail_deg_double", label: "Tilt fail, two-line plate (deg)" },
    ],
  },
  {
    title: "Vehicle and image",
    fields: [
      { key: "area_frac_warn", label: "Vehicle area warn" },
      { key: "area_frac_fail", label: "Vehicle area fail" },
      { key: "closeup_frac", label: "Close-up share" },
      { key: "short_side_warn_px", label: "Short side warn (px)" },
      { key: "short_side_fail_px", label: "Short side fail (px)" },
    ],
  },
  {
    title: "Appearance",
    fields: [
      { key: "appearance_low", label: "Appearance low" },
      { key: "appearance_high", label: "Appearance high" },
    ],
  },
  {
    title: "Unreadable streak",
    note: "used by gate checks from plan 4d",
    fields: [
      { key: "streak_consecutive", label: "Streak consecutive" },
      { key: "streak_window", label: "Streak window" },
      { key: "streak_share", label: "Streak share" },
    ],
  },
];

const KEYS = GROUPS.flatMap((group) => group.fields.map((field) => field.key));

function toDraft(settings: RecognitionSettings): Draft {
  return Object.fromEntries(KEYS.map((key) => [key, String(settings[key])])) as Draft;
}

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
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  // The form follows the server's copy: first load, and again after a save.
  useEffect(() => {
    if (settings.data) setDraft(toDraft(settings.data));
  }, [settings.data]);

  const forbidden = settings.error instanceof ApiError && settings.error.status === 403;

  const save = async () => {
    if (!draft) return;
    setError(null);
    setSaved(false);
    const body = {} as Record<Key, number>;
    for (const key of KEYS) {
      const text = draft[key].trim();
      const value = Number(text);
      if (text === "" || !Number.isFinite(value)) {
        setError(new Error(`${key}: enter a number`));
        return;
      }
      body[key] = value;
    }
    setSaving(true);
    try {
      // The PUT replaces the document, so what the form does not edit goes back as read.
      await api.put<RecognitionSettings>("/api/v1/settings/recognition", {
        ...settings.data,
        ...body,
      });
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
