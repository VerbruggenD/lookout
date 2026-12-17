import { afterEach, describe, expect, it, vi } from "vitest";
import { apiFetch, fetchUsers, login, updateMe } from "@/lib/api";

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
