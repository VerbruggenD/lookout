import { afterEach, describe, expect, it, vi } from "vitest";
import {
  apiFetch,
  createClose,
  createEnvelope,
  fetchClosePreview,
  fetchProjection,
  fetchUsers,
  login,
  reorderEnvelopes,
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

describe("planner API", () => {
  const ok = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

  it("sends envelope, order and close requests as JSON", async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(ok({})));
    vi.stubGlobal("fetch", fetchMock);

    await createEnvelope({ name: "Vacation", kind: "savings_goal", rule_mode: "remainder", rule_value: 0 });
    await reorderEnvelopes([3, 1, 2]);
    await createClose({ month: "2027-01-01", balances: [{ real_account_id: 1, balance_cents: 100 }], spent: [], adjustments: [] });

    const calls = fetchMock.mock.calls as [string, RequestInit][];
    expect(calls.map(([url, init]) => [url, init.method])).toEqual([
      ["/api/envelopes", "POST"],
      ["/api/envelopes/order", "PUT"],
      ["/api/closes", "POST"],
    ]);
    expect(JSON.parse(String(calls[1][1].body))).toEqual({ ids: [3, 1, 2] });
  });

  it("builds projection and close preview URLs", async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(ok({})));
    vi.stubGlobal("fetch", fetchMock);

    await fetchProjection(24);
    await fetchClosePreview("2027-01");

    expect(fetchMock.mock.calls.map((call) => call[0])).toEqual([
      "/api/projection?months=24",
      "/api/closes/preview?month=2027-01",
    ]);
  });

  it("joins validation messages from a 422 response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: [{ msg: "Value error, choose a name" }] }), { status: 422 }),
      ),
    );

    await expect(fetchProjection()).rejects.toThrow("choose a name");
  });
});
