"use client";

import { FormEvent, useEffect, useState } from "react";
import { RequireAuth } from "@/components/require-auth";
import { useAuth } from "@/components/auth-provider";
import { BalanceChart } from "@/components/balance-chart";
import {
  fetchProjection,
  fetchAgendaEntries,
  type AgendaEntry,
  type ProjectionExclusionReason,
  type ProjectionGranularity,
  type ProjectionParams,
  type ProjectionResponse,
} from "@/lib/api";
import { defaultProjectionWindow, formatWarning } from "@/lib/chart";
import { formatCents, parseEuroToCents } from "@/lib/money";

function todayInputValue(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

type DashboardForm = {
  start_date: string;
  end_date: string;
  granularity: ProjectionGranularity;
  floor: string;
};

function initialForm(): DashboardForm {
  const window = defaultProjectionWindow(todayInputValue());
  return {
    start_date: window.start_date,
    end_date: window.end_date,
    granularity: "daily",
    floor: "0",
  };
}

function initialQuery(): ProjectionParams {
  const window = defaultProjectionWindow(todayInputValue());
  return {
    start_date: window.start_date,
    end_date: window.end_date,
    granularity: "daily",
    floor_cents: 0,
  };
}

const EXCLUSION_REASON_LABELS: Record<ProjectionExclusionReason, string> = {
  account_balance_unknown: "account has no balance snapshot",
  transfer_source_balance_unknown: "transfer source account has no balance snapshot",
  transfer_target_balance_unknown: "transfer target account has no balance snapshot",
};

function Dashboard() {
  const { user } = useAuth();
  const [form, setForm] = useState<DashboardForm>(initialForm);
  const [query, setQuery] = useState<ProjectionParams>(initialQuery);
  const [projection, setProjection] = useState<ProjectionResponse | null>(null);
  const [agenda, setAgenda] = useState<AgendaEntry[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [result, entries] = await Promise.all([fetchProjection(query), fetchAgendaEntries({ from_date: query.start_date, to_date: query.end_date })]);
        if (!cancelled) { setProjection(result); setAgenda(entries); }
      } catch (requestError) {
        if (!cancelled) {
          setProjection(null);
          setError(
            requestError instanceof Error
              ? requestError.message
              : "Failed to load projection",
          );
        }
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [query]);

  function handleApply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (!form.start_date || !form.end_date) {
      setFormError("Choose both a start date and an end date.");
      return;
    }
    if (form.end_date < form.start_date) {
      setFormError("The end date must not be before the start date.");
      return;
    }
    const floorCents = parseEuroToCents(form.floor);
    if (floorCents === null) {
      setFormError("Enter a valid floor amount in euro, for example 500.00.");
      return;
    }
    setIsLoading(true);
    setError(null);
    setQuery({
      start_date: form.start_date,
      end_date: form.end_date,
      granularity: form.granularity,
      floor_cents: floorCents,
    });
  }

  const warnings: string[] = [];
  if (projection) {
    const combinedWarning = formatWarning(
      projection.combined_first_below_floor_date,
      projection.floor_cents,
      "Combined balance",
    );
    if (combinedWarning) warnings.push(combinedWarning);
    for (const account of projection.accounts) {
      const warning = formatWarning(
        account.first_below_floor_date,
        projection.floor_cents,
        `${account.name} balance`,
      );
      if (warning) warnings.push(warning);
    }
  }

  const exclusionGroups = new Map<ProjectionExclusionReason, number>();
  if (projection) {
    for (const item of projection.excluded) {
      exclusionGroups.set(item.reason, (exclusionGroups.get(item.reason) ?? 0) + 1);
    }
  }

  const summaryRows: {
    key: string;
    name: string;
    current: number | null;
    min: number | null;
    minDate: string | null;
  }[] = [];
  if (projection) {
    if (projection.combined_points.length > 0) {
      summaryRows.push({
        key: "combined",
        name: "Combined",
        current: projection.combined_points[0].balance_cents,
        min: projection.combined_min_balance_cents,
        minDate: projection.combined_min_balance_date,
      });
    }
    for (const account of projection.accounts) {
      summaryRows.push({
        key: `account-${account.account_id}`,
        name: account.name,
        current:
          account.points.length > 0
            ? account.points[0].balance_cents
            : null,
        min: account.min_balance_cents,
        minDate: account.min_balance_date,
      });
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Hi, {user?.email}</h1>
        <p className="mt-1 text-sm text-slate-500">
          Projected balances from current snapshots and forecast items. Read the curve
          before making payments.
        </p>
      </div>

      <form
        className="rounded-xl border border-slate-200 bg-white p-4"
        onSubmit={handleApply}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label htmlFor="projection-start-date" className="block text-sm font-medium">
              Start date
            </label>
            <input
              id="projection-start-date"
              type="date"
              value={form.start_date}
              onChange={(event) =>
                setForm((current) => ({ ...current, start_date: event.target.value }))
              }
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div>
            <label htmlFor="projection-end-date" className="block text-sm font-medium">
              End date
            </label>
            <input
              id="projection-end-date"
              type="date"
              value={form.end_date}
              onChange={(event) =>
                setForm((current) => ({ ...current, end_date: event.target.value }))
              }
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div>
            <label htmlFor="projection-granularity" className="block text-sm font-medium">
              Granularity
            </label>
            <select
              id="projection-granularity"
              value={form.granularity}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  granularity: event.target.value as ProjectionGranularity,
                }))
              }
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
            </select>
          </div>

          <div>
            <label htmlFor="projection-floor" className="block text-sm font-medium">
              Low-balance floor (EUR)
            </label>
            <input
              id="projection-floor"
              type="text"
              inputMode="decimal"
              placeholder="0.00"
              value={form.floor}
              onChange={(event) =>
                setForm((current) => ({ ...current, floor: event.target.value }))
              }
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        {formError ? (
          <p role="alert" className="mt-3 text-sm text-red-600">
            {formError}
          </p>
        ) : null}

        <div className="mt-3 flex justify-end">
          <button
            type="submit"
            disabled={isLoading}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
          >
            Apply
          </button>
        </div>
      </form>

      <section aria-label="Agenda timeline" className="rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="font-semibold">Agenda timeline</h2>
        {agenda.length ? <ol className="mt-3 space-y-2 border-l border-slate-200 pl-4">
          {agenda.map((entry) => <li key={entry.id} className="relative text-sm">
            <span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-indigo-500" />
            <time className="font-medium text-slate-500" dateTime={entry.date}>{entry.date}</time>
            <span className="ml-2 font-medium">{entry.title}</span>
            {entry.notes ? <p className="text-slate-500">{entry.notes}</p> : null}
          </li>)}
        </ol> : <p className="mt-2 text-sm text-slate-500">No agenda markers in this date range.</p>}
      </section>

      {error ? (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      ) : null}

      {isLoading ? (
        <p className="text-sm text-slate-500">Loading projection...</p>
      ) : projection ? (
        <>
          {warnings.length > 0 ? (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-red-50 p-4 text-red-800"
            >
              <p className="font-semibold">Low balance warning</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">
                {warnings.map((warning, index) => (
                  <li key={`${index}-${warning}`}>{warning}</li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
              {projection.accounts.length === 0
                ? "No accounts with a known balance yet. Add a balance snapshot to see a projection."
                : `No balance drops below ${formatCents(projection.floor_cents)} in this window.`}
            </p>
          )}

          {exclusionGroups.size > 0 ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              <p className="font-semibold">
                {projection.excluded.length}{" "}
                {projection.excluded.length === 1
                  ? "forecast item was"
                  : "forecast items were"}{" "}
                excluded from this projection
              </p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {Array.from(exclusionGroups.entries()).map(([reason, count]) => (
                  <li key={reason}>
                    {count} × {EXCLUSION_REASON_LABELS[reason]}
                  </li>
                ))}
              </ul>
              <p className="mt-1 text-amber-800">
                Forecast items need an account balance. Set a balance snapshot on the
                affected accounts to include them.
              </p>
            </div>
          ) : null}

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <BalanceChart
              title="Combined balance"
              points={projection.combined_points}
              floorCents={projection.floor_cents}
              ariaLabel="Combined balance projection chart"
            />
          </div>

          {projection.accounts.length > 0 ? (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {projection.accounts.map((account) => (
                <div
                  key={account.account_id}
                  className="rounded-xl border border-slate-200 bg-white p-4"
                >
                  <BalanceChart
                    title={account.name}
                    points={account.points}
                    floorCents={projection.floor_cents}
                    ariaLabel={`${account.name} balance projection chart`}
                  />
                </div>
              ))}
            </div>
          ) : null}

          {summaryRows.length > 0 ? (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <caption className="px-4 pt-4 text-left text-sm font-medium text-slate-700">
                  Balance summary
                </caption>
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-3 font-medium">Account</th>
                    <th className="px-4 py-3 text-right font-medium">Current</th>
                    <th className="px-4 py-3 text-right font-medium">Lowest</th>
                    <th className="px-4 py-3 font-medium">Lowest on</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {summaryRows.map((row) => (
                    <tr key={row.key}>
                      <td className="px-4 py-3 font-medium">{row.name}</td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        {row.current !== null ? formatCents(row.current) : "—"}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        {row.min !== null ? formatCents(row.min) : "—"}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">{row.minDate ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

export default function Home() {
  return (
    <RequireAuth>
      <Dashboard />
    </RequireAuth>
  );
}
