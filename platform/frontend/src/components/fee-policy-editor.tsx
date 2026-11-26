"use client";

/**
 * Fee policies per vehicle class - spec 2026-09-17 section 5.2.
 *
 * One tab per class. The form follows the policy's mode, and the preview quotes
 * the UNSAVED draft (POST /api/v1/settings/fee_quote), so an admin sees what a
 * change charges before saving it. A 422 from the API appears under the field
 * it names.
 */

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { ApiError, api } from "@/lib/api";
import { TZ, fmtFee } from "@/lib/format";
import { Badge, Button, Card, ErrorNote, Field, Spinner, inputClass } from "@/components/ui";
import type {
  FeeMode,
  FeePolicy,
  FeePolicyInput,
  FeeQuote,
  NightBasis,
  VehicleClass,
} from "@/lib/types";

type Tab = VehicleClass | "default";
type FieldErrors = Record<string, string>;
type Setter = (key: keyof FeePolicyInput, value: FeePolicyInput[keyof FeePolicyInput]) => void;

const TABS: { key: Tab; label: string }[] = [
  { key: "motorbike", label: "Motorbike" },
  { key: "car", label: "Car" },
  { key: "default", label: "Default (no class)" },
];

/** Parent spec section 5.1's worked examples, in lot time. */
const EXAMPLES = [
  { label: "08:00 → 18:01", entry: "08:00", exit: "18:01", nextDay: false },
  { label: "08:00 → 21:01", entry: "08:00", exit: "21:01", nextDay: false },
  { label: "20:00 → 23:30", entry: "20:00", exit: "23:30", nextDay: false },
  { label: "Overnight, 20:00 → 07:00", entry: "20:00", exit: "07:00", nextDay: true },
];

function classOf(tab: Tab): VehicleClass | null {
  return tab === "default" ? null : tab;
}

/** The policy a tab opens on: its active policy, or its first. */
function defaultPolicy(list: FeePolicy[]): FeePolicy | null {
  return list.find((policy) => policy.is_active) ?? list[0] ?? null;
}

function blankPolicy(tab: Tab): FeePolicyInput {
  return {
    name: "",
    vehicle_class: classOf(tab),
    mode: "flat",
    flat_fee: 0,
    night_flat_fee: null,
    night_from: null,
    night_basis: "overlap",
    curfew_at: null,
    overtime_block_minutes: 60,
    overtime_block_fee: 0,
    overnight_fee: null,
    free_minutes: 15,
    first_block_minutes: 60,
    first_block_fee: 10000,
    additional_block_minutes: 60,
    additional_block_fee: 10000,
    daily_cap: null,
    currency: "VND",
    is_active: false,
  };
}

function inputOf(policy: FeePolicy): FeePolicyInput {
  const copy: Partial<FeePolicy> = { ...policy };
  delete copy.id;
  return copy as FeePolicyInput;
}

/** Today's date in the lot's timezone, as YYYY-MM-DD. */
function lotToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(new Date());
}

function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** A datetime-local value, read as lot time. Vietnam keeps +07:00 all year. */
function lotInstant(local: string): string {
  return `${local.length === 16 ? `${local}:00` : local}+07:00`;
}

/** An API error keyed by field. FastAPI's 422 is a list of {loc, msg}; a model
 * check names its field at the start of msg ("night_from: required when ..."). */
function fieldErrors(error: unknown): FieldErrors {
  if (!(error instanceof ApiError)) {
    return { form: error instanceof Error ? error.message : String(error) };
  }
  if (error.status !== 422) return { form: error.message };
  try {
    const detail = JSON.parse(error.message) as { loc?: (string | number)[]; msg: string }[];
    const errors: FieldErrors = {};
    for (const item of detail) {
      const last = item.loc?.[item.loc.length - 1];
      let field = typeof last === "string" && last !== "body" && last !== "policy" ? last : "form";
      let message = item.msg.replace(/^Value error, /, "");
      const named = /^([a-z_]+): (.*)$/.exec(message);
      if (named) {
        field = named[1];
        message = named[2];
      }
      errors[field] = message;
    }
    return errors;
  } catch {
    return { form: error.message };
  }
}

export function FeePolicyEditor({ editable }: { editable: boolean }) {
  const queryClient = useQueryClient();
  const policies = useQuery({
    queryKey: ["fee-policies"],
    queryFn: () => api.get<FeePolicy[]>("/api/v1/settings/fee_policy"),
  });
  const [tab, setTab] = useState<Tab>("motorbike");
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [draft, setDraft] = useState<FeePolicyInput | null>(null);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [note, setNote] = useState<string | null>(null);

  const inTab = useMemo(
    () => (policies.data ?? []).filter((policy) => policy.vehicle_class === classOf(tab)),
    [policies.data, tab],
  );
  const active = inTab.find((policy) => policy.is_active) ?? null;

  // A tab opens on its active policy, or its first one. This runs from the tab
  // button's click handler, not an effect keyed on policies.data, so that a
  // background reload - e.g. the one save() triggers below - never yanks the
  // form away from a policy the admin just opened, created or saved.
  const selectTab = (next: Tab) => {
    if (next === tab) return;
    setTab(next);
    const list = (policies.data ?? []).filter((policy) => policy.vehicle_class === classOf(next));
    const first = defaultPolicy(list);
    setEditing(first ? first.id : null);
    setDraft(first ? inputOf(first) : null);
    setErrors({});
    setNote(null);
  };

  // First load only: before anything has been selected, open the current tab's
  // default policy once the list arrives. Guarded on `editing` so a later
  // reload of an already-open (or mid-edit, or brand new) tab leaves the
  // selection alone - selectTab above is what changes it after that.
  useEffect(() => {
    if (editing !== null) return;
    const first = defaultPolicy(inTab);
    if (first) {
      setEditing(first.id);
      setDraft(inputOf(first));
    }
  }, [inTab, editing]);

  const open = (policy: FeePolicy) => {
    setEditing(policy.id);
    setDraft(inputOf(policy));
    setErrors({});
    setNote(null);
  };

  const create = () => {
    setEditing("new");
    setDraft(blankPolicy(tab));
    setErrors({});
    setNote(null);
  };

  const set: Setter = (key, value) =>
    setDraft((current) => (current ? ({ ...current, [key]: value } as FeePolicyInput) : current));

  const save = async () => {
    if (!draft) return;
    setErrors({});
    setNote(null);
    try {
      const saved =
        editing === "new" || editing === null
          ? await api.post<FeePolicy>("/api/v1/settings/fee_policy", draft)
          : await api.patch<FeePolicy>(`/api/v1/settings/fee_policy/${editing}`, draft);
      // Select what was just saved directly from the response, rather than
      // relying on the list reload below to re-derive it - a just-saved policy
      // that is not the active one for its class must stay open, not jump to
      // whichever policy IS active.
      setEditing(saved.id);
      setDraft(inputOf(saved));
      setNote(`Saved "${saved.name}". It applies to sessions that close from now on.`);
      await queryClient.invalidateQueries({ queryKey: ["fee-policies"] });
    } catch (exc) {
      setErrors(fieldErrors(exc));
    }
  };

  if (policies.isLoading) return <Spinner />;
  if (policies.error) return <ErrorNote error={policies.error} />;

  const tabLabel = TABS.find((option) => option.key === tab)?.label ?? "";
  const replaces = draft?.is_active && active && active.id !== editing ? active : null;

  return (
    <Card title="Fee policies">
      <div className="mb-4 flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800">
        {TABS.map((option) => (
          <button
            key={option.key}
            onClick={() => selectTab(option.key)}
            className={[
              "-mb-px border-b-2 px-3 py-2 text-sm transition",
              tab === option.key
                ? "border-sky-600 font-medium text-sky-700 dark:text-sky-300"
                : "border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-slate-100",
            ].join(" ")}
          >
            {option.label}
          </button>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-4">
        <aside className="space-y-1.5">
          {inTab.map((policy) => (
            <button
              key={policy.id}
              onClick={() => open(policy)}
              className={[
                "flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm",
                editing === policy.id
                  ? "bg-sky-50 text-sky-800 dark:bg-sky-950/50 dark:text-sky-200"
                  : "hover:bg-slate-100 dark:hover:bg-slate-800",
              ].join(" ")}
            >
              <span className="truncate">{policy.name}</span>
              <span className="flex shrink-0 gap-1">
                <Badge>{policy.mode}</Badge>
                {policy.is_active && <Badge tone="green">active</Badge>}
              </span>
            </button>
          ))}
          {inTab.length === 0 && (
            <p className="text-sm text-slate-500 dark:text-slate-400">
              No policy for this class yet.
              {tab !== "default" && " Its sessions are billed on the default policy."}
            </p>
          )}
          {editable && (
            <Button size="sm" onClick={create}>
              New policy
            </Button>
          )}
        </aside>

        <div className="space-y-4 lg:col-span-3">
          {draft ? (
            <>
              <PolicyForm draft={draft} errors={errors} editable={editable} set={set} />
              {editable && (
                <div className="flex flex-wrap items-center gap-3 border-t border-slate-200 pt-3 dark:border-slate-800">
                  <Button variant="primary" onClick={save}>
                    Save policy
                  </Button>
                  {replaces && (
                    <span className="text-xs text-amber-700 dark:text-amber-300">
                      Saving switches off &quot;{replaces.name}&quot;, the active {tabLabel.toLowerCase()} policy.
                    </span>
                  )}
                  {errors.form && <span className="text-xs text-rose-600 dark:text-rose-400">{errors.form}</span>}
                  {note && <span className="text-xs text-slate-500 dark:text-slate-400">{note}</span>}
                </div>
              )}
              <Preview draft={draft} />
            </>
          ) : (
            <p className="text-sm text-slate-500 dark:text-slate-400">Select a policy, or create one.</p>
          )}
        </div>
      </div>
    </Card>
  );
}

function FieldError({ message }: { message?: string }) {
  if (!message) return null;
  return <p className="mt-1 text-xs text-rose-600 dark:text-rose-400">{message}</p>;
}

function NumberField({
  label,
  value,
  onChange,
  error,
  disabled,
  hint,
  nullable = false,
}: {
  label: string;
  value: number | null;
  onChange: (value: number | null) => void;
  error?: string;
  disabled: boolean;
  hint?: string;
  nullable?: boolean;
}) {
  return (
    <div>
      <Field label={label} hint={hint}>
        <input
          type="number"
          min={0}
          className={inputClass}
          disabled={disabled}
          placeholder={nullable ? "none" : undefined}
          value={value ?? ""}
          onChange={(e) =>
            onChange(e.target.value === "" ? (nullable ? null : 0) : Number(e.target.value))
          }
        />
      </Field>
      <FieldError message={error} />
    </div>
  );
}

function TimeField({
  label,
  value,
  onChange,
  error,
  disabled,
}: {
  label: string;
  value: string | null;
  onChange: (value: string | null) => void;
  error?: string;
  disabled: boolean;
}) {
  return (
    <div>
      <Field label={label}>
        <input
          type="time"
          className={inputClass}
          disabled={disabled}
          value={value?.slice(0, 5) ?? ""}
          onChange={(e) => onChange(e.target.value ? `${e.target.value}:00` : null)}
        />
      </Field>
      <FieldError message={error} />
    </div>
  );
}

function PolicyForm({
  draft,
  errors,
  editable,
  set,
}: {
  draft: FeePolicyInput;
  errors: FieldErrors;
  editable: boolean;
  set: Setter;
}) {
  const disabled = !editable;
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <Field label="Name">
            <input
              className={inputClass}
              disabled={disabled}
              value={draft.name}
              onChange={(e) => set("name", e.target.value)}
            />
          </Field>
          <FieldError message={errors.name} />
        </div>
        <Field label="Mode">
          <select
            className={inputClass}
            disabled={disabled}
            value={draft.mode}
            onChange={(e) => set("mode", e.target.value as FeeMode)}
          >
            <option value="flat">Flat, by time of day</option>
            <option value="block">Blocks, by duration</option>
          </select>
        </Field>
        <label className="flex items-end gap-2 pb-2 text-sm text-slate-700 dark:text-slate-200">
          <input
            type="checkbox"
            disabled={disabled}
            checked={draft.is_active}
            onChange={(e) => set("is_active", e.target.checked)}
          />
          Active
        </label>
      </div>

      {draft.mode === "flat" ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <NumberField label="Base fee" disabled={disabled} value={draft.flat_fee}
            error={errors.flat_fee} onChange={(value) => set("flat_fee", value ?? 0)} />
          <NumberField label="Night fee" nullable disabled={disabled} value={draft.night_flat_fee}
            error={errors.night_flat_fee} onChange={(value) => set("night_flat_fee", value)} />
          <TimeField label="Night from" disabled={disabled} value={draft.night_from}
            error={errors.night_from} onChange={(value) => set("night_from", value)} />
          <Field label="Night fee applies when the stay">
            <select
              className={inputClass}
              disabled={disabled}
              value={draft.night_basis}
              onChange={(e) => set("night_basis", e.target.value as NightBasis)}
            >
              <option value="overlap">overlaps the night</option>
              <option value="entry">starts at night</option>
              <option value="exit">ends at night</option>
            </select>
          </Field>
          <TimeField label="Curfew" disabled={disabled} value={draft.curfew_at}
            error={errors.curfew_at} onChange={(value) => set("curfew_at", value)} />
          <NumberField label="Overtime block (minutes)" disabled={disabled} value={draft.overtime_block_minutes}
            error={errors.overtime_block_minutes} onChange={(value) => set("overtime_block_minutes", value ?? 60)} />
          <NumberField label="Overtime block fee" disabled={disabled} value={draft.overtime_block_fee}
            error={errors.overtime_block_fee} onChange={(value) => set("overtime_block_fee", value ?? 0)} />
          <NumberField label="Overnight fee" nullable disabled={disabled} value={draft.overnight_fee}
            hint="A stay that crosses midnight" error={errors.overnight_fee}
            onChange={(value) => set("overnight_fee", value)} />
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <NumberField label="Free minutes" disabled={disabled} value={draft.free_minutes}
            error={errors.free_minutes} onChange={(value) => set("free_minutes", value ?? 0)} />
          <NumberField label="First block (minutes)" disabled={disabled} value={draft.first_block_minutes}
            error={errors.first_block_minutes} onChange={(value) => set("first_block_minutes", value ?? 60)} />
          <NumberField label="First block fee" disabled={disabled} value={draft.first_block_fee}
            error={errors.first_block_fee} onChange={(value) => set("first_block_fee", value ?? 0)} />
          <NumberField label="Additional block (minutes)" disabled={disabled} value={draft.additional_block_minutes}
            error={errors.additional_block_minutes} onChange={(value) => set("additional_block_minutes", value ?? 60)} />
          <NumberField label="Additional block fee" disabled={disabled} value={draft.additional_block_fee}
            error={errors.additional_block_fee} onChange={(value) => set("additional_block_fee", value ?? 0)} />
          <NumberField label="Daily cap" nullable disabled={disabled} value={draft.daily_cap}
            error={errors.daily_cap} onChange={(value) => set("daily_cap", value)} />
        </div>
      )}
    </div>
  );
}

function Preview({ draft }: { draft: FeePolicyInput }) {
  const today = lotToday();
  const [entry, setEntry] = useState(`${today}T08:00`);
  const [exit, setExit] = useState(`${today}T18:01`);

  const quote = useQuery({
    queryKey: ["fee-draft-quote", draft, entry, exit],
    queryFn: () =>
      api.post<FeeQuote>("/api/v1/settings/fee_quote", {
        // A new policy may have no name yet; a quote does not need one.
        policy: { ...draft, name: draft.name || "draft" },
        entry_ts: lotInstant(entry),
        exit_ts: lotInstant(exit),
      }),
    placeholderData: keepPreviousData,
    retry: false,
  });

  const example = (item: (typeof EXAMPLES)[number]) => {
    setEntry(`${today}T${item.entry}`);
    setExit(`${item.nextDay ? addDays(today, 1) : today}T${item.exit}`);
  };

  const problem = quote.error ? Object.values(fieldErrors(quote.error)).join(" ") : null;

  return (
    <section className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800">
      <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100">
        Preview, before saving
      </h3>
      <div className="flex flex-wrap gap-2">
        {EXAMPLES.map((item) => (
          <Button key={item.label} size="sm" onClick={() => example(item)}>
            {item.label}
          </Button>
        ))}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Entry (lot time)">
          <input
            type="datetime-local"
            className={inputClass}
            value={entry}
            onChange={(e) => setEntry(e.target.value)}
          />
        </Field>
        <Field label="Exit (lot time)">
          <input
            type="datetime-local"
            className={inputClass}
            value={exit}
            onChange={(e) => setExit(e.target.value)}
          />
        </Field>
        <div className="text-sm">
          <p className="text-lg font-semibold tabular-nums">
            {quote.data && !problem ? fmtFee(quote.data.fee, quote.data.currency) : "—"}
          </p>
          <p className="text-xs text-slate-500 dark:text-slate-400">{problem ?? quote.data?.breakdown}</p>
        </div>
      </div>
    </section>
  );
}
