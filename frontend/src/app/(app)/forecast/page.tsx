"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { RequireAuth } from "@/components/require-auth";
import {
  createForecastItem,
  deleteForecastItem,
  fetchAccounts,
  fetchForecastItems,
  updateForecastItem,
  type Account,
  type ForecastItem,
  type ForecastKind,
} from "@/lib/api";
import {
  buildForecastPayload,
  emptyForecastForm,
  forecastToFormState,
  formatRecurrence,
  toForecastUpdateInput,
  type ForecastFormState,
  type RecurrenceFormFrequency,
} from "@/lib/forecast-form";
import { formatCents } from "@/lib/money";

function todayInputValue(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

function Forecast() {
  const [items, setItems] = useState<ForecastItem[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const [isFormOpen, setIsFormOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState<ForecastFormState>(() => emptyForecastForm(""));

  const refresh = useCallback(async () => {
    const [nextItems, nextAccounts] = await Promise.all([
      fetchForecastItems(),
      fetchAccounts(),
    ]);
    setItems(nextItems);
    setAccounts(nextAccounts);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [nextItems, nextAccounts] = await Promise.all([
          fetchForecastItems(),
          fetchAccounts(),
        ]);
        if (!cancelled) {
          setItems(nextItems);
          setAccounts(nextAccounts);
        }
      } catch (requestError) {
        if (!cancelled) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : "Failed to load forecast items",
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

  function updateForm<K extends keyof ForecastFormState>(
    key: K,
    value: ForecastFormState[K],
  ) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function handleOpenAdd() {
    setError(null);
    setFormError(null);
    setEditingId(null);
    setForm(emptyForecastForm(todayInputValue()));
    setIsFormOpen(true);
  }

  function handleStartEdit(item: ForecastItem) {
    setError(null);
    setFormError(null);
    setEditingId(item.id);
    setForm(forecastToFormState(item));
    setIsFormOpen(true);
  }

  function handleCancelForm() {
    setFormError(null);
    setEditingId(null);
    setIsFormOpen(false);
    setForm(emptyForecastForm(""));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    const result = buildForecastPayload(form);
    if (!result.ok) {
      setFormError(result.error);
      return;
    }

    setIsBusy(true);
    try {
      if (editingId !== null) {
        await updateForecastItem(editingId, toForecastUpdateInput(result.payload));
      } else {
        await createForecastItem(result.payload);
      }
      await refresh();
      setEditingId(null);
      setIsFormOpen(false);
      setForm(emptyForecastForm(""));
    } catch (requestError) {
      setFormError(
        requestError instanceof Error
          ? requestError.message
          : "Failed to save forecast item",
      );
    } finally {
      setIsBusy(false);
    }
  }

  async function handleDelete(item: ForecastItem) {
    if (!window.confirm(`Delete ${item.description}?`)) return;
    setError(null);
    setFormError(null);
    setIsBusy(true);
    try {
      await deleteForecastItem(item.id);
      if (editingId === item.id) {
        setEditingId(null);
        setIsFormOpen(false);
        setForm(emptyForecastForm(""));
      }
      await refresh();
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Failed to delete forecast item",
      );
    } finally {
      setIsBusy(false);
    }
  }

  const accountNames = new Map(accounts.map((account) => [account.id, account.name]));
  const accountName = (id: number) => accountNames.get(id) ?? `Account #${id}`;
  const transferTargets = accounts.filter(
    (account) => String(account.id) !== form.account_id,
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Forecast</h1>
          <p className="mt-1 text-sm text-slate-500">
            Planned incomes, expenses and transfers. Estimates can vary between their low
            and high amounts.
          </p>
        </div>
        {!isFormOpen && !isLoading ? (
          <button
            type="button"
            onClick={handleOpenAdd}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
          >
            Add forecast item
          </button>
        ) : null}
      </div>

      {error ? (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      ) : null}

      {isLoading ? (
        <p className="text-sm text-slate-500">Loading...</p>
      ) : (
        <>
          {isFormOpen ? (
            <form
              className="space-y-4 rounded-xl border border-slate-200 bg-white p-4"
              onSubmit={(event) => void handleSubmit(event)}
            >
              <div className="flex items-center justify-between gap-3">
                <h2 className="font-semibold">
                  {editingId !== null ? "Edit forecast item" : "Add forecast item"}
                </h2>
              </div>

              {formError ? (
                <p role="alert" className="text-sm text-red-600">
                  {formError}
                </p>
              ) : null}

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div>
                  <label htmlFor="forecast-kind" className="block text-sm font-medium">
                    Kind
                  </label>
                  <select
                    id="forecast-kind"
                    value={form.kind}
                    onChange={(event) =>
                      updateForm("kind", event.target.value as ForecastKind)
                    }
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="income">Income</option>
                    <option value="expense">Expense</option>
                    <option value="transfer">Transfer</option>
                  </select>
                </div>

                <div>
                  <label htmlFor="forecast-account" className="block text-sm font-medium">
                    Account
                  </label>
                  <select
                    id="forecast-account"
                    value={form.account_id}
                    onChange={(event) => {
                      const nextAccount = event.target.value;
                      setForm((current) => ({
                        ...current,
                        account_id: nextAccount,
                        transfer_to_account_id:
                          current.transfer_to_account_id === nextAccount
                            ? ""
                            : current.transfer_to_account_id,
                      }));
                    }}
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="" disabled>
                      Select an account
                    </option>
                    {accounts.map((account) => (
                      <option key={account.id} value={account.id}>
                        {account.name}
                      </option>
                    ))}
                  </select>
                </div>

                {form.kind === "transfer" ? (
                  <div>
                    <label
                      htmlFor="forecast-transfer-account"
                      className="block text-sm font-medium"
                    >
                      Transfer to account
                    </label>
                    <select
                      id="forecast-transfer-account"
                      value={form.transfer_to_account_id}
                      onChange={(event) =>
                        updateForm("transfer_to_account_id", event.target.value)
                      }
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                    >
                      <option value="" disabled>
                        Select a target account
                      </option>
                      {transferTargets.map((account) => (
                        <option key={account.id} value={account.id}>
                          {account.name}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : null}

                <div>
                  <label
                    htmlFor="forecast-description"
                    className="block text-sm font-medium"
                  >
                    Description
                  </label>
                  <input
                    id="forecast-description"
                    type="text"
                    value={form.description}
                    onChange={(event) => updateForm("description", event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label htmlFor="forecast-amount" className="block text-sm font-medium">
                    Amount (EUR)
                  </label>
                  <input
                    id="forecast-amount"
                    type="text"
                    inputMode="decimal"
                    placeholder="1234.56"
                    value={form.amount}
                    onChange={(event) => updateForm("amount", event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label
                    htmlFor="forecast-amount-low"
                    className="block text-sm font-medium"
                  >
                    Low amount (EUR, optional)
                  </label>
                  <input
                    id="forecast-amount-low"
                    type="text"
                    inputMode="decimal"
                    placeholder="e.g. 1000.00"
                    value={form.amount_low}
                    onChange={(event) => updateForm("amount_low", event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label
                    htmlFor="forecast-amount-high"
                    className="block text-sm font-medium"
                  >
                    High amount (EUR, optional)
                  </label>
                  <input
                    id="forecast-amount-high"
                    type="text"
                    inputMode="decimal"
                    placeholder="e.g. 1200.00"
                    value={form.amount_high}
                    onChange={(event) => updateForm("amount_high", event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label
                    htmlFor="forecast-slack-days"
                    className="block text-sm font-medium"
                  >
                    Slack days (optional)
                  </label>
                  <input
                    id="forecast-slack-days"
                    type="number"
                    min={0}
                    step={1}
                    value={form.slack_days}
                    onChange={(event) => updateForm("slack_days", event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label
                    htmlFor="forecast-start-date"
                    className="block text-sm font-medium"
                  >
                    Start date
                  </label>
                  <input
                    id="forecast-start-date"
                    type="date"
                    value={form.start_date}
                    onChange={(event) => updateForm("start_date", event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label
                    htmlFor="forecast-end-date"
                    className="block text-sm font-medium"
                  >
                    End date (optional)
                  </label>
                  <input
                    id="forecast-end-date"
                    type="date"
                    value={form.end_date}
                    onChange={(event) => updateForm("end_date", event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label
                    htmlFor="forecast-recurrence-frequency"
                    className="block text-sm font-medium"
                  >
                    Recurrence
                  </label>
                  <select
                    id="forecast-recurrence-frequency"
                    value={form.recurrence_frequency}
                    onChange={(event) =>
                      updateForm(
                        "recurrence_frequency",
                        event.target.value as RecurrenceFormFrequency,
                      )
                    }
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="none">One-off</option>
                    <option value="weekly">Weekly</option>
                    <option value="monthly">Monthly</option>
                    <option value="yearly">Yearly</option>
                  </select>
                </div>

                {form.recurrence_frequency !== "none" ? (
                  <div>
                    <label
                      htmlFor="forecast-recurrence-interval"
                      className="block text-sm font-medium"
                    >
                      Interval (every N{" "}
                      {form.recurrence_frequency === "weekly"
                        ? "weeks"
                        : form.recurrence_frequency === "monthly"
                          ? "months"
                          : "years"}
                      )
                    </label>
                    <input
                      id="forecast-recurrence-interval"
                      type="number"
                      min={1}
                      step={1}
                      value={form.recurrence_interval}
                      onChange={(event) =>
                        updateForm("recurrence_interval", event.target.value)
                      }
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>
                ) : null}

                {form.recurrence_frequency === "monthly" ||
                form.recurrence_frequency === "yearly" ? (
                  <div>
                    <label
                      htmlFor="forecast-day-of-month"
                      className="block text-sm font-medium"
                    >
                      Day of month (optional)
                    </label>
                    <input
                      id="forecast-day-of-month"
                      type="number"
                      min={1}
                      max={31}
                      step={1}
                      value={form.day_of_month}
                      onChange={(event) =>
                        updateForm("day_of_month", event.target.value)
                      }
                      className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>
                ) : null}

                <div className="flex items-end">
                  <label
                    htmlFor="forecast-confirmed"
                    className="flex items-center gap-2 pb-2 text-sm"
                  >
                    <input
                      id="forecast-confirmed"
                      type="checkbox"
                      checked={form.is_confirmed}
                      onChange={(event) =>
                        updateForm("is_confirmed", event.target.checked)
                      }
                    />
                    Confirmed
                  </label>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="submit"
                  disabled={isBusy}
                  className="rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-60"
                >
                  {editingId !== null ? "Save changes" : "Add forecast item"}
                </button>
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={handleCancelForm}
                  className="rounded-md border border-slate-300 px-3 py-2 text-sm hover:bg-slate-100 disabled:opacity-60"
                >
                  Cancel
                </button>
              </div>
            </form>
          ) : null}

          {items.length === 0 ? (
            <p className="text-sm text-slate-500">No forecast items yet.</p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-3 font-medium">Description</th>
                    <th className="px-4 py-3 font-medium">Account</th>
                    <th className="px-4 py-3 font-medium">Kind</th>
                    <th className="px-4 py-3 text-right font-medium">Amount</th>
                    <th className="px-4 py-3 font-medium">Start</th>
                    <th className="px-4 py-3 font-medium">End</th>
                    <th className="px-4 py-3 font-medium">Recurrence</th>
                    <th className="px-4 py-3 font-medium">Certainty</th>
                    <th className="px-4 py-3">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {items.map((item) => {
                    const kindLabel =
                      item.kind === "transfer" && item.transfer_to_account_id !== null
                        ? `transfer → ${accountName(item.transfer_to_account_id)}`
                        : item.kind;
                    return (
                      <tr
                        key={item.id}
                        className={editingId === item.id ? "bg-slate-50" : undefined}
                      >
                        <td className="px-4 py-3 font-medium">{item.description}</td>
                        <td className="px-4 py-3">{accountName(item.account_id)}</td>
                        <td className="px-4 py-3 whitespace-nowrap">{kindLabel}</td>
                        <td className="px-4 py-3 text-right font-medium whitespace-nowrap">
                          {formatCents(item.amount_cents)}
                        </td>
                        <td className="px-4 py-3 whitespace-nowrap">{item.start_date}</td>
                        <td className="px-4 py-3 whitespace-nowrap">
                          {item.end_date ?? "—"}
                        </td>
                        <td className="px-4 py-3 whitespace-nowrap">
                          {formatRecurrence(item.recurrence_rule, item.start_date)}
                        </td>
                        <td className="px-4 py-3">
                          <span
                            className={`rounded-full px-2 py-0.5 text-xs ${
                              item.is_confirmed
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-amber-50 text-amber-700"
                            }`}
                          >
                            {item.is_confirmed ? "Confirmed" : "Estimate"}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex justify-end gap-2">
                            <button
                              type="button"
                              disabled={isBusy}
                              aria-label={`Edit ${item.description}`}
                              onClick={() => handleStartEdit(item)}
                              className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-100 disabled:opacity-60"
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              disabled={isBusy}
                              aria-label={`Delete ${item.description}`}
                              onClick={() => void handleDelete(item)}
                              className="rounded border border-red-300 px-2 py-1 text-xs text-red-700 hover:bg-red-50 disabled:opacity-60"
                            >
                              Delete
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default function ForecastPage() {
  return (
    <RequireAuth>
      <Forecast />
    </RequireAuth>
  );
}
