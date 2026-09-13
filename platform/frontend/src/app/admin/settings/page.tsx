"use client";

/** Settings - doc 06 section 7.9: fee policy, thresholds, retention, users, audit. */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, can, qs, tokens } from "@/lib/api";
import { fmtDateTime, fmtDuration, fmtFee } from "@/lib/format";
import {
  Badge,
  Button,
  Card,
  ErrorNote,
  Field,
  Spinner,
  Table,
  inputClass,
} from "@/components/ui";
import type { AuditEntry, FeePolicy, Page, User } from "@/lib/types";

export default function SettingsPage() {
  const user = tokens.user();
  const isAdmin = can(user?.role, "admin");

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Settings</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Fee policy, platform thresholds, retention, accounts and the audit log.
        </p>
      </header>

      <FeeSection editable={isAdmin} />
      <ThresholdsSection />
      {isAdmin ? (
        <>
          <UsersSection />
          <AuditSection />
        </>
      ) : (
        <Card title="Accounts and audit">
          <p className="text-sm text-slate-500">
            Visible to administrators only. Your role is <strong>{user?.role}</strong>.
          </p>
        </Card>
      )}
    </div>
  );
}

function FeeSection({ editable }: { editable: boolean }) {
  const queryClient = useQueryClient();
  const policies = useQuery({
    queryKey: ["fee-policies"],
    queryFn: () => api.get<FeePolicy[]>("/api/v1/settings/fee_policy"),
  });
  const active = policies.data?.find((p) => p.is_active);
  const [draft, setDraft] = useState<FeePolicy | null>(null);
  const [preview, setPreview] = useState(7200);
  const [note, setNote] = useState<string | null>(null);

  const quote = useQuery({
    queryKey: ["fee-quote", preview],
    queryFn: () => {
      // The tariff depends on time of day, not only duration, so the preview
      // needs two instants, not a single duration - hence the fixed 08:00
      // start below. But this call passes no vehicle_class, so fee_quote
      // always resolves the class-less DEFAULT policy (0001's "Default
      // hourly", BLOCK mode) - never the per-class FLAT policies (Motorbike,
      // Car) this branch seeds, which are the ones with a night rate, a
      // curfew and an overnight flat fee. The class-less policy has none of
      // those tiers, so this preview only ever sweeps its plain block
      // pricing (free/first/additional block, daily cap) across duration. A
      // per-class preview is plan 2's UI - there is no vehicle_class
      // selector on this page yet. The 08:00 anchor is also the BROWSER's
      // local time, not necessarily the lot's (Asia/Ho_Chi_Minh).
      const entry = new Date();
      entry.setHours(8, 0, 0, 0);
      const exit = new Date(entry.getTime() + preview * 1000);
      return api.get<{ fee: number; currency: string; breakdown: string }>(
        `/api/v1/settings/fee_quote${qs({
          entry_ts: entry.toISOString(),
          exit_ts: exit.toISOString(),
        })}`,
      );
    },
  });

  const current = draft ?? active;

  const save = async () => {
    if (!current) return;
    try {
      const body = {
        name: current.name,
        free_minutes: current.free_minutes,
        first_block_minutes: current.first_block_minutes,
        first_block_fee: current.first_block_fee,
        additional_block_minutes: current.additional_block_minutes,
        additional_block_fee: current.additional_block_fee,
        daily_cap: current.daily_cap,
        currency: current.currency,
        is_active: true,
      };
      await api.patch(`/api/v1/settings/fee_policy/${current.id}`, body);
      setNote("Fee policy saved. It applies to sessions closed from now on.");
      setDraft(null);
      await queryClient.invalidateQueries({ queryKey: ["fee-policies"] });
      await quote.refetch();
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "Save failed");
    }
  };

  if (policies.isLoading) return <Spinner />;
  if (policies.error) return <ErrorNote error={policies.error} />;
  if (!current) return <Card title="Fee policy"><p className="text-sm">No policy defined.</p></Card>;

  const numeric = (key: keyof FeePolicy, label: string, hint?: string) => (
    <Field label={label} hint={hint}>
      <input
        type="number"
        min={0}
        className={inputClass}
        disabled={!editable}
        value={(current[key] as number) ?? 0}
        onChange={(e) =>
          setDraft({ ...current, [key]: Number(e.target.value) } as FeePolicy)
        }
      />
    </Field>
  );

  return (
    <Card title="Fee policy (OD-4)">
      <p className="mb-3 text-xs text-slate-500">
        Block-based. A flat hourly rate is the special case where both block sizes
        are 60 minutes with the same fee — which is exactly what OD-4 describes.
      </p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Name">
          <input
            className={inputClass}
            disabled={!editable}
            value={current.name}
            onChange={(e) => setDraft({ ...current, name: e.target.value })}
          />
        </Field>
        {numeric("free_minutes", "Free minutes", "A stay within this is free")}
        {numeric("first_block_minutes", "First block (minutes)")}
        {numeric("first_block_fee", "First block fee")}
        {numeric("additional_block_minutes", "Additional block (minutes)")}
        {numeric("additional_block_fee", "Additional block fee")}
        {numeric("daily_cap", "Daily cap", "Per started 24 h period")}
        <Field label="Currency">
          <input
            className={inputClass}
            disabled={!editable}
            maxLength={3}
            value={current.currency}
            onChange={(e) => setDraft({ ...current, currency: e.target.value.toUpperCase() })}
          />
        </Field>
      </div>

      <div className="mt-4 flex flex-wrap items-end gap-3 border-t border-slate-200 pt-3 dark:border-slate-800">
        <Field label="Preview a stay of">
          <select
            className={inputClass}
            value={preview}
            onChange={(e) => setPreview(Number(e.target.value))}
          >
            {/* This quotes the class-less DEFAULT (BLOCK-mode) policy, not a
                per-class one - see the comment above the fee_quote call. It
                has no night rate, curfew or overnight tier to sweep through,
                so this range is just a spread of durations relevant to ITS
                block pricing. A per-class preview is plan 2's UI. */}
            {[600, 1800, 3600, 7200, 14400, 28800, 36000, 39600, 43200, 46800, 50400, 54000, 86400, 172800].map(
              (s) => (
                <option key={s} value={s}>
                  {fmtDuration(s)}
                </option>
              ),
            )}
          </select>
        </Field>
        <div className="text-sm">
          <p className="font-semibold">
            {quote.data ? fmtFee(quote.data.fee, quote.data.currency) : "—"}
          </p>
          <p className="text-xs text-slate-500">{quote.data?.breakdown}</p>
        </div>
        {editable && (
          <Button variant="primary" onClick={save} disabled={!draft}>
            Save policy
          </Button>
        )}
        {note && <span className="text-xs text-slate-500">{note}</span>}
      </div>
    </Card>
  );
}

function ThresholdsSection() {
  const thresholds = useQuery({
    queryKey: ["thresholds"],
    queryFn: () => api.get<Record<string, number>>("/api/v1/settings/thresholds"),
  });
  const retention = useQuery({
    queryKey: ["retention"],
    queryFn: () => api.get<Record<string, number>>("/api/v1/settings/retention"),
  });

  return (
    <Card title="Thresholds and retention">
      <p className="mb-3 text-xs text-slate-500">
        Read-only here. These come from the environment, and a change that survives
        a restart has to be made in <code>.env</code> — a form that silently diverged
        from the file the process actually reads would be worse than no form.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">Behaviour</h3>
          <dl className="space-y-1 text-sm">
            {Object.entries(thresholds.data ?? {}).map(([key, value]) => (
              <div key={key} className="flex justify-between">
                <dt className="text-slate-600 dark:text-slate-300">{key}</dt>
                <dd className="font-mono tabular-nums">{String(value)}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">
            Retention (FR-7.9, NFR-9)
          </h3>
          <dl className="space-y-1 text-sm">
            {Object.entries(retention.data ?? {}).map(([key, value]) => (
              <div key={key} className="flex justify-between">
                <dt className="text-slate-600 dark:text-slate-300">{key}</dt>
                <dd className="font-mono tabular-nums">{String(value)} days</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </Card>
  );
}

function UsersSection() {
  const queryClient = useQueryClient();
  const users = useQuery({ queryKey: ["users"], queryFn: () => api.get<User[]>("/api/v1/users") });
  const [form, setForm] = useState({ username: "", password: "", role: "viewer" });
  const [note, setNote] = useState<string | null>(null);

  const create = async () => {
    try {
      await api.post("/api/v1/users", form);
      setNote(`User ${form.username} created.`);
      setForm({ username: "", password: "", role: "viewer" });
      await queryClient.invalidateQueries({ queryKey: ["users"] });
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "Failed");
    }
  };

  return (
    <Card title="Accounts (FR-8.10)">
      <Table head={["Username", "Role", "Active", "Created", ""]}>
        {(users.data ?? []).map((row) => (
          <tr key={row.id}>
            <td className="px-3 py-2 font-medium">{row.username}</td>
            <td className="px-3 py-2">
              <Badge tone={row.role === "admin" ? "violet" : row.role === "operator" ? "sky" : "slate"}>
                {row.role}
              </Badge>
            </td>
            <td className="px-3 py-2">{row.is_active ? "yes" : "no"}</td>
            <td className="px-3 py-2">{fmtDateTime(row.created_at)}</td>
            <td className="px-3 py-2">
              <Button
                size="sm"
                onClick={async () => {
                  await api.patch(`/api/v1/users/${row.id}`, { is_active: !row.is_active });
                  await queryClient.invalidateQueries({ queryKey: ["users"] });
                }}
              >
                {row.is_active ? "Disable" : "Enable"}
              </Button>
            </td>
          </tr>
        ))}
      </Table>

      <div className="mt-4 flex flex-wrap items-end gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
        <Field label="Username">
          <input
            className={inputClass}
            value={form.username}
            onChange={(e) => setForm({ ...form, username: e.target.value })}
          />
        </Field>
        <Field label="Password" hint="At least 8 characters">
          <input
            type="password"
            className={inputClass}
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />
        </Field>
        <Field label="Role">
          <select
            className={inputClass}
            value={form.role}
            onChange={(e) => setForm({ ...form, role: e.target.value })}
          >
            <option value="viewer">viewer</option>
            <option value="operator">operator</option>
            <option value="admin">admin</option>
          </select>
        </Field>
        <Button variant="primary" onClick={create}>
          Create user
        </Button>
        {note && <span className="text-xs text-slate-500">{note}</span>}
      </div>
    </Card>
  );
}

function AuditSection() {
  const [page, setPage] = useState(1);
  const audit = useQuery({
    queryKey: ["audit", page],
    queryFn: () => api.get<Page<AuditEntry>>(`/api/v1/audit${qs({ page, page_size: 50 })}`),
  });
  const pages = Math.max(1, Math.ceil((audit.data?.total ?? 0) / 50));

  return (
    <Card title="Audit log (FR-8.11)">
      {audit.isLoading ? (
        <Spinner />
      ) : (
        <>
          <Table head={["When", "Actor", "Action", "Entity", "Detail", "IP"]}>
            {(audit.data?.items ?? []).map((row) => (
              <tr key={row.id}>
                <td className="px-3 py-1.5 whitespace-nowrap">{fmtDateTime(row.ts)}</td>
                <td className="px-3 py-1.5">{row.username ?? "—"}</td>
                <td className="px-3 py-1.5 font-mono text-xs">{row.action}</td>
                <td className="px-3 py-1.5">
                  {row.entity ? `${row.entity} ${row.entity_id ?? ""}` : "—"}
                </td>
                <td className="max-w-md truncate px-3 py-1.5 text-xs text-slate-500">
                  {row.detail ? JSON.stringify(row.detail) : "—"}
                </td>
                <td className="px-3 py-1.5 text-xs">{row.ip ?? "—"}</td>
              </tr>
            ))}
          </Table>
          <div className="mt-3 flex items-center justify-between text-sm">
            <span className="text-slate-500">
              {audit.data?.total ?? 0} entries · page {page} of {pages}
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
  );
}
