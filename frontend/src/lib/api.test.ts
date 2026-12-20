import { afterEach, describe, expect, it, vi } from "vitest";
import {
  apiFetch,
  createAccount,
  createAccountSnapshot,
  deleteAccount,
  fetchAccountBalance,
  fetchAccountSnapshots,
  fetchAccounts,
  fetchBalances,
  fetchUsers,
  login,
  updateAccount,
  updateMe,
} from "@/lib/api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiFetch", () => {
  it("uses a relative URL and includes credentials", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch<{ ok: boolean }>("/api/health")).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/health",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("surfaces the detail of a failed request", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Bad credentials" }), { status: 400 }),
      ),
    );

    await expect(login("a@example.com", "wrong")).rejects.toThrow("Bad credentials");
  });

  it("calls admin user endpoints with JSON and credentials", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: 1, email: "a@example.com" }), { status: 200 }),
      );
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchUsers()).resolves.toEqual([]);
    await expect(updateMe({ email: "a@example.com" })).resolves.toMatchObject({ id: 1 });
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/users",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/users/me",
      expect.objectContaining({
        method: "PATCH",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
});

describe("accounts API", () => {
  it("lists accounts with a GET request", async () => {
    const accounts = [
      {
        id: 1,
        name: "Main",
        type: "checking",
        iban: "BE68539007547034",
        currency: "EUR",
        is_active: true,
        created_at: "2026-01-01T00:00:00Z",
      },
    ];
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(accounts), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchAccounts()).resolves.toEqual(accounts);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/accounts",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(fetchMock.mock.calls[0][1]).not.toHaveProperty("method");
  });

  it("creates, updates and deletes accounts with JSON bodies", async () => {
    const account = {
      id: 2,
      name: "Savings",
      type: "savings",
      iban: "BE68539007547034",
      currency: "EUR",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(account), { status: 201 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ...account, name: "House" }), { status: 200 }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      createAccount({
        name: "Savings",
        type: "savings",
        iban: "BE68539007547034",
        currency: "EUR",
      }),
    ).resolves.toMatchObject({ id: 2 });
    await expect(updateAccount(2, { name: "House", is_active: false })).resolves.toMatchObject({
      name: "House",
    });
    await expect(deleteAccount(2)).resolves.toBeUndefined();

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/accounts",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: "Savings",
          type: "savings",
          iban: "BE68539007547034",
          currency: "EUR",
        }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/accounts/2",
      expect.objectContaining({
        method: "PATCH",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: "House", is_active: false }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "/api/accounts/2",
      expect.objectContaining({ method: "DELETE", credentials: "include" }),
    );
  });

  it("surfaces a 403 detail when a member tries to create an account", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "You do not have enough privileges" }), {
          status: 403,
        }),
      ),
    );

    await expect(
      createAccount({ name: "Main", type: "checking", iban: "BE68539007547034" }),
    ).rejects.toThrow("You do not have enough privileges");
  });

  it("surfaces a 409 detail when deleting an account with forecast items", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ detail: "Account still has forecast items and cannot be deleted" }),
          { status: 409 },
        ),
      ),
    );

    await expect(deleteAccount(1)).rejects.toThrow(
      "Account still has forecast items and cannot be deleted",
    );
  });
});

describe("balances and snapshots API", () => {
  it("fetches balances from /api/accounts/balances", async () => {
    const response = {
      accounts: [
        {
          id: 1,
          name: "Main",
          type: "checking",
          is_active: true,
          balance_cents: 123456,
          as_of_date: "2026-01-15",
          source: "manual",
        },
      ],
      combined_balance_cents: 123456,
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(response), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchBalances()).resolves.toEqual(response);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/accounts/balances",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("fetches snapshots and the derived balance for an account", async () => {
    const snapshots = [
      {
        id: 5,
        account_id: 1,
        as_of_date: "2026-01-15",
        balance_cents: 123456,
        source: "manual",
        created_at: "2026-01-15T10:00:00Z",
      },
    ];
    const balance = {
      balance_cents: 123456,
      as_of_date: "2026-01-15",
      source: "manual",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(snapshots), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(balance), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchAccountSnapshots(1)).resolves.toEqual(snapshots);
    await expect(fetchAccountBalance(1)).resolves.toEqual(balance);
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/accounts/1/snapshots",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/accounts/1/balance",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("creates a manual snapshot with a JSON body", async () => {
    const snapshot = {
      id: 6,
      account_id: 1,
      as_of_date: "2026-02-01",
      balance_cents: 250000,
      source: "manual",
      created_at: "2026-02-01T09:00:00Z",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(snapshot), { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      createAccountSnapshot(1, { as_of_date: "2026-02-01", balance_cents: 250000 }),
    ).resolves.toEqual(snapshot);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/accounts/1/snapshots",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ as_of_date: "2026-02-01", balance_cents: 250000 }),
      }),
    );
  });

  it("surfaces a 403 detail on snapshot creation", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Not authenticated" }), { status: 403 }),
      ),
    );

    await expect(
      createAccountSnapshot(1, { as_of_date: "2026-02-01", balance_cents: 250000 }),
    ).rejects.toThrow("Not authenticated");
  });

  it("surfaces validation-error details from a 422 array", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: [{ msg: "Value error, IBAN must be 15 to 34 letters and digits" }],
          }),
          { status: 422 },
        ),
      ),
    );

    await expect(
      createAccount({ name: "Main", type: "checking", iban: "bad" }),
    ).rejects.toThrow("Value error, IBAN must be 15 to 34 letters and digits");
  });
});
