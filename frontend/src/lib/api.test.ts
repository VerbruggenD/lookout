import { afterEach, describe, expect, it, vi } from "vitest";
import {
  apiFetch,
  createAccount,
  createAccountSnapshot,
  createAllocationRule,
  createForecastItem,
  createPotAllocation,
  createVirtualAccount,
  deleteAccount,
  deleteAllocationRule,
  deleteForecastItem,
  fetchAccountBalance,
  fetchAccountSnapshots,
  fetchAllocationRule,
  fetchAllocationRules,
  fetchAccounts,
  fetchBalances,
  fetchForecastItems,
  fetchProjection,
  fetchPotAllocations,
  fetchVirtualAccountBalance,
  fetchVirtualAccounts,
  fetchUsers,
  login,
  updateAccount,
  updateAllocationRule,
  updateForecastItem,
  updateMe,
  updateVirtualAccount,
  deleteVirtualAccount,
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

describe("forecast items API", () => {
  const item = {
    id: 7,
    account_id: 1,
    transfer_to_account_id: null,
    kind: "income" as const,
    description: "Salary",
    amount_cents: 250000,
    amount_low_cents: null,
    amount_high_cents: null,
    slack_days: 0,
    start_date: "2026-01-01",
    end_date: null,
    recurrence_rule: { frequency: "monthly" as const, interval: 1, day_of_month: 25 },
    is_confirmed: false,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };

  it("lists forecast items with and without query filters", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([item]), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchForecastItems()).resolves.toEqual([item]);
    await expect(fetchForecastItems({ account_id: 3 })).resolves.toEqual([]);
    await expect(fetchForecastItems({ account_id: 3, kind: "expense" })).resolves.toEqual([]);

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/forecast-items",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(fetchMock.mock.calls[0][1]).not.toHaveProperty("method");
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/forecast-items?account_id=3",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "/api/forecast-items?account_id=3&kind=expense",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("creates, updates and deletes forecast items", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(item), { status: 201 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ...item, description: "Raised salary" }), { status: 200 }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    const createInput = {
      account_id: 1,
      kind: "income" as const,
      description: "Salary",
      amount_cents: 250000,
      start_date: "2026-01-01",
      recurrence_rule: { frequency: "monthly" as const, interval: 1, day_of_month: 25 },
    };
    await expect(createForecastItem(createInput)).resolves.toMatchObject({ id: 7 });
    await expect(
      updateForecastItem(7, { description: "Raised salary", amount_cents: 300000 }),
    ).resolves.toMatchObject({ description: "Raised salary" });
    await expect(deleteForecastItem(7)).resolves.toBeUndefined();

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/forecast-items",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(createInput),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/forecast-items/7",
      expect.objectContaining({
        method: "PATCH",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ description: "Raised salary", amount_cents: 300000 }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "/api/forecast-items/7",
      expect.objectContaining({ method: "DELETE", credentials: "include" }),
    );
  });

  it("surfaces forecast item error details", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          new Response(JSON.stringify({ detail: "Forecast item not found" }), { status: 404 }),
        )
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              detail: [{ msg: "Value error, transfer_to_account_id is required for transfers" }],
            }),
            { status: 422 },
          ),
        ),
    );

    await expect(deleteForecastItem(99)).rejects.toThrow("Forecast item not found");
    await expect(
      createForecastItem({
        account_id: 1,
        kind: "transfer",
        description: "To savings",
        amount_cents: 1000,
        start_date: "2026-01-01",
      }),
    ).rejects.toThrow("Value error, transfer_to_account_id is required for transfers");
  });
});

describe("projection API", () => {
  const projection = {
    start_date: "2026-01-01",
    end_date: "2026-03-31",
    granularity: "daily" as const,
    floor_cents: 0,
    accounts: [
      {
        account_id: 1,
        name: "Main checking",
        points: [
          { date: "2026-01-01", balance_cents: 100000 },
          { date: "2026-01-02", balance_cents: 120000 },
        ],
        min_balance_cents: 100000,
        min_balance_date: "2026-01-01",
        first_below_floor_date: null,
      },
    ],
    combined_points: [
      { date: "2026-01-01", balance_cents: 100000 },
      { date: "2026-01-02", balance_cents: 120000 },
    ],
    combined_min_balance_cents: 100000,
    combined_min_balance_date: "2026-01-01",
    combined_first_below_floor_date: null,
    excluded: [{ item_id: 7, reason: "account_balance_unknown" as const }],
  };

  it("fetches the projection with required query parameters", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(projection), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      fetchProjection({ start_date: "2026-01-01", end_date: "2026-03-31" }),
    ).resolves.toEqual(projection);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/projection?start_date=2026-01-01&end_date=2026-03-31",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(fetchMock.mock.calls[0][1]).not.toHaveProperty("method");
  });

  it("includes granularity and floor when defined, including zero", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(projection), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(projection), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await fetchProjection({
      start_date: "2026-01-01",
      end_date: "2026-03-31",
      granularity: "weekly",
      floor_cents: 25000,
    });
    await fetchProjection({
      start_date: "2026-01-01",
      end_date: "2026-03-31",
      granularity: "daily",
      floor_cents: 0,
    });

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/projection?start_date=2026-01-01&end_date=2026-03-31&granularity=weekly&floor_cents=25000",
      expect.objectContaining({ credentials: "include" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/projection?start_date=2026-01-01&end_date=2026-03-31&granularity=daily&floor_cents=0",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("surfaces projection error details", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ detail: "projection window must not exceed 3660 days" }),
          { status: 422 },
        ),
      ),
    );

    await expect(
      fetchProjection({ start_date: "2016-01-01", end_date: "2026-12-31" }),
    ).rejects.toThrow("projection window must not exceed 3660 days");
  });
});

describe("virtual accounts and pot allocations API", () => {
  it("lists, creates, updates and deletes virtual accounts and fetches the ledger balance", async () => {
    const account = { id: 3, backing_account_id: 1, name: "Holiday", kind: "savings", is_active: true, created_at: "2026-01-01T00:00:00Z" };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([account]), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(account), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ...account, name: "Trip" }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ balance_cents: 5000 }), { status: 200 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchVirtualAccounts()).resolves.toEqual([account]);
    await expect(createVirtualAccount({ backing_account_id: 1, name: "Holiday", kind: "savings" })).resolves.toEqual(account);
    await expect(updateVirtualAccount(3, { name: "Trip" })).resolves.toMatchObject({ name: "Trip" });
    await expect(fetchVirtualAccountBalance(3)).resolves.toEqual({ balance_cents: 5000 });
    await expect(deleteVirtualAccount(3)).resolves.toBeUndefined();
    expect(fetchMock.mock.calls.map((call) => call[0])).toEqual([
      "/api/virtual-accounts", "/api/virtual-accounts", "/api/virtual-accounts/3",
      "/api/virtual-accounts/3/balance", "/api/virtual-accounts/3",
    ]);
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: "POST", body: JSON.stringify({ backing_account_id: 1, name: "Holiday", kind: "savings" }) });
    expect(fetchMock.mock.calls[2][1]).toMatchObject({ method: "PATCH", body: JSON.stringify({ name: "Trip" }) });
  });

  it("lists and creates pot allocations using backend snake_case fields", async () => {
    const allocation = { id: 8, virtual_account_id: 3, date: "2026-02-01", amount_cents: 5000, kind: "allocate", note: "Monthly", created_at: "2026-02-01T00:00:00Z" };
    const input = { virtual_account_id: 3, date: "2026-02-01", amount_cents: 5000, kind: "allocate" as const, note: "Monthly" };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([allocation]), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(allocation), { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchPotAllocations()).resolves.toEqual([allocation]);
    await expect(createPotAllocation(input)).resolves.toEqual(allocation);
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/pot-allocations", expect.objectContaining({ credentials: "include" }));
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/pot-allocations", expect.objectContaining({ method: "POST", body: JSON.stringify(input) }));
  });
});

describe("allocation rules API", () => {
  it("lists, reads, creates, replaces, and deletes rules with backend fields intact", async () => {
    const rule = {
      id: 21, scenario_id: 4, virtual_account_id: 3, source_item_id: 8,
      mode: "percent" as const, value: 1250, start_date: "2026-03-01", end_date: "2026-12-31",
    };
    const fixedInput = {
      scenario_id: 4, virtual_account_id: 3, source_item_id: 9,
      mode: "fixed" as const, value: 12345, start_date: "2026-04-01", end_date: null,
    };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([rule]), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(rule), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ...rule, ...fixedInput }), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(rule), { status: 200 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchAllocationRules()).resolves.toEqual([rule]);
    await expect(fetchAllocationRule(21)).resolves.toEqual(rule);
    await expect(createAllocationRule(fixedInput)).resolves.toMatchObject({ mode: "fixed", value: 12345 });
    await expect(updateAllocationRule(21, rule)).resolves.toEqual(rule);
    await expect(deleteAllocationRule(21)).resolves.toBeUndefined();

    expect(fetchMock.mock.calls.map((call) => call[0])).toEqual([
      "/api/allocation-rules", "/api/allocation-rules/21", "/api/allocation-rules",
      "/api/allocation-rules/21", "/api/allocation-rules/21",
    ]);
    expect(fetchMock.mock.calls[2][1]).toMatchObject({
      method: "POST", body: JSON.stringify(fixedInput),
    });
    expect(fetchMock.mock.calls[3][1]).toMatchObject({ method: "PUT", body: JSON.stringify(rule) });
    expect(fetchMock.mock.calls[4][1]).toMatchObject({ method: "DELETE" });
    expect(fetchMock.mock.calls[3][1]).toMatchObject({ credentials: "include" });
  });
});
