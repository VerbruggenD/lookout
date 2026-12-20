"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { RequireAuth } from "@/components/require-auth";
import { useAuth } from "@/components/auth-provider";
import {
  createAccount,
  createAccountSnapshot,
  deleteAccount,
  fetchAccounts,
  fetchBalances,
  updateAccount,
  type Account,
  type AccountBalanceSummary,
  type AccountType,
  type BalancesResponse,
} from "@/lib/api";
import { formatCents, parseEuroToCents } from "@/lib/money";

function todayInputValue(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

function Accounts() {
  const { user: me } = useAuth();
  const [balances, setBalances] = useState<BalancesResponse | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [snapshotFor, setSnapshotFor] = useState<number | null>(null);
  const [snapshotDate, setSnapshotDate] = useState("");
  const [snapshotAmount, setSnapshotAmount] = useState("");

  const [editingId, setEditingId] = useState<number | null>(null);
  const [editName, setEditName] = useState("");
  const [editIban, setEditIban] = useState("");
  const [editIsActive, setEditIsActive] = useState(true);

  const [newName, setNewName] = useState("");
  const [newType, setNewType] = useState<AccountType>("checking");
  const [newIban, setNewIban] = useState("");
  const [newCurrency, setNewCurrency] = useState("EUR");

  const refresh = useCallback(async () => {
    const [nextBalances, nextAccounts] = await Promise.all([fetchBalances(), fetchAccounts()]);
    setBalances(nextBalances);
    setAccounts(nextAccounts);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [nextBalances, nextAccounts] = await Promise.all([
          fetchBalances(),
          fetchAccounts(),
        ]);
        if (!cancelled) {
          setBalances(nextBalances);
          setAccounts(nextAccounts);
        }
      } catch (requestError) {
        if (!cancelled) {
          setError(
            requestError instanceof Error ? requestError.message : "Failed to load accounts",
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

  function handleOpenSnapshot(accountId: number) {
    setError(null);
    setSnapshotFor(accountId);
    setSnapshotDate(todayInputValue());
    setSnapshotAmount("");
  }

  async function handleCreateSnapshot(event: FormEvent<HTMLFormElement>, accountId: number) {
    event.preventDefault();
    setError(null);
    if (!snapshotDate) {
      setError("Choose a balance date.");
      return;
    }
    const cents = parseEuroToCents(snapshotAmount);
    if (cents === null) {
      setError("Enter a valid euro amount, for example 1234.56.");
      return;
    }
    setIsBusy(true);
    try {
      await createAccountSnapshot(accountId, {
        as_of_date: snapshotDate,
        balance_cents: cents,
      });
      setSnapshotFor(null);
      setSnapshotAmount("");
      await refresh();
    } catch (requestError) {
      setError(
        requestError instanceof Error ? requestError.message : "Failed to save balance",
      );
    } finally {
      setIsBusy(false);
    }
  }

  async function handleCreateAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const name = newName.trim();
    const iban = newIban.trim();
    const currency = newCurrency.trim() || "EUR";
    if (!name || !iban) {
      setError("Account name and IBAN are required.");
      return;
    }
    setIsBusy(true);
    try {
      await createAccount({ name, type: newType, iban, currency });
      setNewName("");
      setNewType("checking");
      setNewIban("");
      setNewCurrency("EUR");
      await refresh();
    } catch (requestError) {
      setError(
        requestError instanceof Error ? requestError.message : "Failed to create account",
      );
    } finally {
      setIsBusy(false);
    }
  }

  function handleStartEdit(account: Account) {
    setError(null);
    setEditingId(account.id);
    setEditName(account.name);
    setEditIban(account.iban);
    setEditIsActive(account.is_active);
  }

  async function handleUpdateAccount(event: FormEvent<HTMLFormElement>, accountId: number) {
    event.preventDefault();
    setError(null);
    const name = editName.trim();
    const iban = editIban.trim();
    if (!name || !iban) {
      setError("Account name and IBAN are required.");
      return;
    }
    setIsBusy(true);
    try {
      await updateAccount(accountId, { name, iban, is_active: editIsActive });
      setEditingId(null);
      await refresh();
    } catch (requestError) {
      setError(
        requestError instanceof Error ? requestError.message : "Failed to update account",
      );
    } finally {
      setIsBusy(false);
    }
  }

  async function handleDeleteAccount(account: AccountBalanceSummary) {
    if (!window.confirm(`Delete ${account.name}?`)) return;
    setError(null);
    setIsBusy(true);
    try {
      await deleteAccount(account.id);
      if (editingId === account.id) setEditingId(null);
      if (snapshotFor === account.id) setSnapshotFor(null);
      await refresh();
    } catch (requestError) {
      setError(
        requestError instanceof Error ? requestError.message : "Failed to delete account",
      );
    } finally {
      setIsBusy(false);
    }
  }

  const accountDetails = new Map(accounts.map((account) => [account.id, account]));
  const hasAnyBalance =
    balances?.accounts.some((account) => account.balance_cents !== null) ?? false;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Accounts</h1>
        <p className="mt-1 text-sm text-slate-500">
          Current balances come from the latest manual snapshot per account.
        </p>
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
          {hasAnyBalance && balances ? (
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-sm text-slate-500">Combined balance</p>
              <p className="text-2xl font-semibold">
                {formatCents(balances.combined_balance_cents)}
              </p>
            </div>
          ) : null}

          {me?.is_superuser ? (
            <form
              className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4"
              onSubmit={handleCreateAccount}
            >
              <div>
                <label htmlFor="new-account-name" className="block text-sm font-medium">
                  Name
                </label>
                <input
                  id="new-account-name"
                  type="text"
                  required
                  value={newName}
                  onChange={(event) => setNewName(event.target.value)}
                  className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="new-account-type" className="block text-sm font-medium">
                  Type
                </label>
                <select
                  id="new-account-type"
                  value={newType}
                  onChange={(event) => setNewType(event.target.value as AccountType)}
                  className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="checking">Checking</option>
                  <option value="savings">Savings</option>
                </select>
              </div>
              <div>
                <label htmlFor="new-account-iban" className="block text-sm font-medium">
                  IBAN
                </label>
                <input
                  id="new-account-iban"
                  type="text"
                  required
                  value={newIban}
                  onChange={(event) => setNewIban(event.target.value)}
                  className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="new-account-currency" className="block text-sm font-medium">
                  Currency
                </label>
                <input
                  id="new-account-currency"
                  type="text"
                  required
                  maxLength={3}
                  value={newCurrency}
                  onChange={(event) => setNewCurrency(event.target.value)}
                  className="mt-1 w-20 rounded-md border border-slate-300 px-3 py-2 text-sm uppercase"
                />
              </div>
              <button
                type="submit"
                disabled={isBusy}
                className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
              >
                Add account
              </button>
            </form>
          ) : null}

          {balances && balances.accounts.length === 0 ? (
            <p className="text-sm text-slate-500">No accounts yet.</p>
          ) : (
            <ul className="space-y-4">
              {balances?.accounts.map((account) => {
                const details = accountDetails.get(account.id);
                return (
                  <li
                    key={account.id}
                    className="rounded-xl border border-slate-200 bg-white p-4"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="font-semibold">{account.name}</h2>
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                            {account.type}
                          </span>
                          <span
                            className={`rounded-full px-2 py-0.5 text-xs ${
                              account.is_active
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-slate-100 text-slate-500"
                            }`}
                          >
                            {account.is_active ? "Active" : "Inactive"}
                          </span>
                        </div>
                        <p className="text-sm text-slate-500">
                          {details ? `${details.iban} · ${details.currency}` : "—"}
                        </p>
                      </div>
                      <div className="text-right">
                        {account.balance_cents !== null ? (
                          <>
                            <p className="text-lg font-semibold">
                              {formatCents(account.balance_cents)}
                            </p>
                            <p className="text-xs text-slate-500">
                              balance as of {account.as_of_date} · source: {account.source}
                            </p>
                          </>
                        ) : (
                          <p className="text-sm text-slate-500">No balance yet</p>
                        )}
                      </div>
                    </div>

                    {editingId === account.id && details ? (
                      <form
                        className="mt-4 flex flex-wrap items-end gap-3 border-t border-slate-100 pt-4"
                        onSubmit={(event) => void handleUpdateAccount(event, account.id)}
                      >
                        <div>
                          <label
                            htmlFor={`edit-account-name-${account.id}`}
                            className="block text-sm font-medium"
                          >
                            Name
                          </label>
                          <input
                            id={`edit-account-name-${account.id}`}
                            type="text"
                            required
                            value={editName}
                            onChange={(event) => setEditName(event.target.value)}
                            className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor={`edit-account-iban-${account.id}`}
                            className="block text-sm font-medium"
                          >
                            IBAN
                          </label>
                          <input
                            id={`edit-account-iban-${account.id}`}
                            type="text"
                            required
                            value={editIban}
                            onChange={(event) => setEditIban(event.target.value)}
                            className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                          />
                        </div>
                        <label className="flex items-center gap-2 pb-2 text-sm">
                          <input
                            type="checkbox"
                            checked={editIsActive}
                            onChange={(event) => setEditIsActive(event.target.checked)}
                          />
                          Active
                        </label>
                        <button
                          type="submit"
                          disabled={isBusy}
                          className="rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-60"
                        >
                          Save
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => setEditingId(null)}
                          className="rounded-md border border-slate-300 px-3 py-2 text-sm hover:bg-slate-100 disabled:opacity-60"
                        >
                          Cancel
                        </button>
                      </form>
                    ) : null}

                    {snapshotFor === account.id ? (
                      <form
                        className="mt-4 flex flex-wrap items-end gap-3 border-t border-slate-100 pt-4"
                        onSubmit={(event) => void handleCreateSnapshot(event, account.id)}
                      >
                        <div>
                          <label
                            htmlFor={`snapshot-date-${account.id}`}
                            className="block text-sm font-medium"
                          >
                            Balance date
                          </label>
                          <input
                            id={`snapshot-date-${account.id}`}
                            type="date"
                            required
                            value={snapshotDate}
                            onChange={(event) => setSnapshotDate(event.target.value)}
                            className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor={`snapshot-amount-${account.id}`}
                            className="block text-sm font-medium"
                          >
                            Balance (EUR)
                          </label>
                          <input
                            id={`snapshot-amount-${account.id}`}
                            type="text"
                            inputMode="decimal"
                            required
                            placeholder="1234.56"
                            value={snapshotAmount}
                            onChange={(event) => setSnapshotAmount(event.target.value)}
                            className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                          />
                        </div>
                        <button
                          type="submit"
                          disabled={isBusy}
                          className="rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-60"
                        >
                          Save balance
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => setSnapshotFor(null)}
                          className="rounded-md border border-slate-300 px-3 py-2 text-sm hover:bg-slate-100 disabled:opacity-60"
                        >
                          Cancel
                        </button>
                      </form>
                    ) : null}

                    <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
                      {snapshotFor === account.id ? null : (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOpenSnapshot(account.id)}
                          className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-100 disabled:opacity-60"
                        >
                          Set balance
                        </button>
                      )}
                      {me?.is_superuser && details ? (
                        <>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleStartEdit(details)}
                            className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-100 disabled:opacity-60"
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleDeleteAccount(account)}
                            className="rounded border border-red-300 px-2 py-1 text-xs text-red-700 hover:bg-red-50 disabled:opacity-60"
                          >
                            Delete
                          </button>
                        </>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

export default function AccountsPage() {
  return (
    <RequireAuth>
      <Accounts />
    </RequireAuth>
  );
}
