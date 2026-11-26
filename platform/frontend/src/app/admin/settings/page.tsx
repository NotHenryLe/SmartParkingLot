"use client";

/** Settings - doc 06 section 7.9: fee policies per class, thresholds, retention, users, audit. */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, can, qs, tokens } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { Badge, Button, Card, Field, Spinner, Table, inputClass } from "@/components/ui";
import { FeePolicyEditor } from "@/components/fee-policy-editor";
import { RecognitionSettingsSection } from "@/components/recognition-settings";
import type { AuditEntry, Page, User } from "@/lib/types";

export default function SettingsPage() {
  const user = tokens.user();
  const isAdmin = can(user?.role, "admin");

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Settings</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Fee policies per vehicle class, platform thresholds, retention, accounts and the audit log.
        </p>
      </header>

      <FeePolicyEditor editable={isAdmin} />
      <ThresholdsSection />
      <RecognitionSettingsSection />
      {isAdmin ? (
        <>
          <UsersSection />
          <AuditSection />
        </>
      ) : (
        <Card title="Accounts and audit">
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Visible to administrators only. Your role is <strong>{user?.role}</strong>.
          </p>
        </Card>
      )}
    </div>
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
      <p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
        Read-only here. These come from the environment, and a change that survives
        a restart has to be made in <code>.env</code> — a form that silently diverged
        from the file the process actually reads would be worse than no form.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500 dark:text-slate-400">Behaviour</h3>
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
          <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500 dark:text-slate-400">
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
        {note && <span className="text-xs text-slate-500 dark:text-slate-400">{note}</span>}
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
                <td className="max-w-md truncate px-3 py-1.5 text-xs text-slate-500 dark:text-slate-400">
                  {row.detail ? JSON.stringify(row.detail) : "—"}
                </td>
                <td className="px-3 py-1.5 text-xs">{row.ip ?? "—"}</td>
              </tr>
            ))}
          </Table>
          <div className="mt-3 flex items-center justify-between text-sm">
            <span className="text-slate-500 dark:text-slate-400">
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
