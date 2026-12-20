"use client";

import { FormEvent, useEffect, useState } from "react";
import { RequireAuth } from "@/components/require-auth";
import {
  createAllocationRule,
  fetchAllocationRules,
  fetchForecastItems,
  fetchVirtualAccounts,
  type AllocationRule,
  type AllocationRuleMode,
  type ForecastItem,
  type VirtualAccount,
} from "@/lib/api";

type RuleForm = {
  scenario_id: string;
  virtual_account_id: string;
  source_item_id: string;
  mode: AllocationRuleMode;
  value: string;
  start_date: string;
  end_date: string;
};

function todayInputValue(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

function isValidDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function emptyForm(): RuleForm {
  return {
    scenario_id: "1",
    virtual_account_id: "",
    source_item_id: "",
    mode: "fixed",
    value: "",
    start_date: todayInputValue(),
    end_date: "",
  };
}

function AllocationRules() {
  const [rules, setRules] = useState<AllocationRule[]>([]);
  const [virtualAccounts, setVirtualAccounts] = useState<VirtualAccount[]>([]);
  const [forecastItems, setForecastItems] = useState<ForecastItem[]>([]);
  const [form, setForm] = useState<RuleForm>(emptyForm);
  const [isLoading, setIsLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [nextRules, nextVirtualAccounts, nextForecastItems] = await Promise.all([
          fetchAllocationRules(),
          fetchVirtualAccounts(),
          fetchForecastItems(),
        ]);
        if (!cancelled) {
          setRules(nextRules);
          setVirtualAccounts(nextVirtualAccounts);
          setForecastItems(nextForecastItems);
        }
      } catch (requestError) {
        if (!cancelled) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : "Failed to load allocation rules",
          );
        }
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  function updateForm<K extends keyof RuleForm>(key: K, value: RuleForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const scenarioId = Number(form.scenario_id);
    const virtualAccountId = Number(form.virtual_account_id);
    const sourceItemId = Number(form.source_item_id);
    const value = Number(form.value);
    if (!Number.isInteger(scenarioId) || scenarioId <= 0) {
      setFormError("Enter a positive whole-number scenario ID.");
      return;
    }
    if (!Number.isInteger(virtualAccountId) || virtualAccountId <= 0) {
      setFormError("Choose a virtual account.");
      return;
    }
    if (!Number.isInteger(sourceItemId) || sourceItemId <= 0) {
      setFormError("Choose a forecast item.");
      return;
    }
    if (!Number.isInteger(value) || value <= 0) {
      setFormError("Enter a positive whole-number value.");
      return;
    }
    if (form.mode === "percent" && value > 10000) {
      setFormError("Percentage values must be between 1 and 10000 basis points.");
      return;
    }
    if (!isValidDate(form.start_date)) {
      setFormError("Choose a valid start date.");
      return;
    }
    if (form.end_date && !isValidDate(form.end_date)) {
      setFormError("Choose a valid end date.");
      return;
    }
    if (form.end_date && form.end_date < form.start_date) {
      setFormError("The end date must be on or after the start date.");
      return;
    }

    setError(null);
    setIsBusy(true);
    try {
      const created = await createAllocationRule({
        scenario_id: scenarioId,
        virtual_account_id: virtualAccountId,
        source_item_id: sourceItemId,
        mode: form.mode,
        value,
        start_date: form.start_date,
        end_date: form.end_date || null,
      });
      setRules((current) =>
        [...current, created].sort(
          (left, right) =>
            left.start_date.localeCompare(right.start_date) || left.id - right.id,
        ),
      );
      setForm(emptyForm());
    } catch (requestError) {
      setFormError(
        requestError instanceof Error
          ? requestError.message
          : "Failed to create allocation rule",
      );
    } finally {
      setIsBusy(false);
    }
  }

  const virtualAccountNames = new Map(
    virtualAccounts.map((account) => [account.id, account.name]),
  );
  const forecastItemNames = new Map(
    forecastItems.map((item) => [item.id, item.description]),
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Allocation rules</h1>
        <p className="mt-1 text-sm text-slate-500">
          Plan how forecast items are allocated to virtual accounts. Fixed values are in
          cents; percentage values are in basis points (100 bp = 1%, 10000 bp = 100%).
        </p>
      </div>

      {error ? (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      ) : null}

      {isLoading ? (
        <p role="status" className="text-sm text-slate-500">
          Loading allocation rules...
        </p>
      ) : (
        <>
          <form
            className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-3"
            onSubmit={(event) => void handleSubmit(event)}
          >
            <h2 className="font-semibold sm:col-span-2 lg:col-span-3">
              Create allocation rule
            </h2>
            {formError ? (
              <p role="alert" className="text-sm text-red-600 sm:col-span-2 lg:col-span-3">
                {formError}
              </p>
            ) : null}
            <label className="text-sm font-medium">
              Scenario ID
              <input
                type="number"
                min="1"
                step="1"
                required
                value={form.scenario_id}
                onChange={(event) => updateForm("scenario_id", event.target.value)}
                className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="text-sm font-medium">
              Virtual account
              <select
                required
                value={form.virtual_account_id}
                onChange={(event) => updateForm("virtual_account_id", event.target.value)}
                className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
              >
                <option value="">Choose a virtual account...</option>
                {virtualAccounts.map((account) => (
                  <option key={account.id} value={account.id}>
                    {account.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-sm font-medium">
              Source forecast item
              <select
                required
                value={form.source_item_id}
                onChange={(event) => updateForm("source_item_id", event.target.value)}
                className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
              >
                <option value="">Choose a forecast item...</option>
                {forecastItems.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.description}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-sm font-medium">
              Allocation mode
              <select
                value={form.mode}
                onChange={(event) =>
                  updateForm("mode", event.target.value as AllocationRuleMode)
                }
                className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
              >
                <option value="fixed">Fixed</option>
                <option value="percent">Percent</option>
              </select>
            </label>
            <label className="text-sm font-medium">
              Value ({form.mode === "fixed" ? "cents" : "basis points"})
              <input
                type="number"
                min="1"
                max={form.mode === "percent" ? "10000" : undefined}
                step="1"
                required
                value={form.value}
                onChange={(event) => updateForm("value", event.target.value)}
                className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="text-sm font-medium">
              Start date
              <input
                type="date"
                required
                value={form.start_date}
                onChange={(event) => updateForm("start_date", event.target.value)}
                className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="text-sm font-medium">
              End date (optional)
              <input
                type="date"
                value={form.end_date}
                onChange={(event) => updateForm("end_date", event.target.value)}
                className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2"
              />
            </label>
            <p className="text-sm text-slate-500 sm:col-span-2 lg:col-span-3">
              {form.mode === "fixed"
                ? "Fixed values are integer euro cents (for example, 1250 = €12.50)."
                : "Percent values are integer basis points: 100 = 1%, 10000 = 100%."}
            </p>
            <button
              type="submit"
              disabled={
                isBusy || virtualAccounts.length === 0 || forecastItems.length === 0
              }
              className="w-fit rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {isBusy ? "Creating..." : "Create rule"}
            </button>
          </form>

          {rules.length === 0 ? (
            <p className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
              No allocation rules yet.
            </p>
          ) : (
            <ul className="space-y-3">
              {rules.map((rule) => (
                <li
                  key={rule.id}
                  className="rounded-xl border border-slate-200 bg-white p-4"
                >
                  <h2 className="font-semibold">
                    {forecastItemNames.get(rule.source_item_id) ??
                      `Forecast item #${rule.source_item_id}`}{" "}
                    to{" "}
                    {virtualAccountNames.get(rule.virtual_account_id) ??
                      `Virtual account #${rule.virtual_account_id}`}
                  </h2>
                  <p className="mt-1 text-sm text-slate-600">
                    {rule.mode === "fixed"
                      ? `${rule.value} cents (fixed)`
                      : `${rule.value} basis points (${(rule.value / 100).toFixed(2)}%)`}
                    {" · "}Scenario {rule.scenario_id}
                    {" · "}From {rule.start_date}
                    {rule.end_date ? ` to ${rule.end_date}` : " · no end date"}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

export default function AllocationRulesPage() {
  return (
    <RequireAuth>
      <AllocationRules />
    </RequireAuth>
  );
}
