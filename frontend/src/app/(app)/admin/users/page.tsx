"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { RequireAuth } from "@/components/require-auth";
import { useAuth } from "@/components/auth-provider";
import {
  createUser,
  deleteUser,
  fetchUsers,
  updateUser,
  type AuthUser,
} from "@/lib/api";

function AdminUsers() {
  const { user: me } = useAuth();
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isSuperuser, setIsSuperuser] = useState(false);
  const [resetFor, setResetFor] = useState<number | null>(null);
  const [newPassword, setNewPassword] = useState("");

  const load = useCallback(async () => {
    setUsers(await fetchUsers());
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await fetchUsers();
        if (!cancelled) setUsers(data);
      } catch (requestError) {
        if (!cancelled) {
          setError(requestError instanceof Error ? requestError.message : "Failed to load users");
        }
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await createUser({ email, password, is_superuser: isSuperuser });
      setEmail("");
      setPassword("");
      setIsSuperuser(false);
      await load();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Failed to create user");
    }
  }

  async function handleToggle(target: AuthUser, field: "is_active" | "is_superuser") {
    setError(null);
    try {
      await updateUser(target.id, { [field]: !target[field] });
      await load();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Update failed");
    }
  }

  async function handleResetPassword(event: FormEvent<HTMLFormElement>, id: number) {
    event.preventDefault();
    setError(null);
    try {
      await updateUser(id, { password: newPassword });
      setResetFor(null);
      setNewPassword("");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Reset failed");
    }
  }

  async function handleDelete(target: AuthUser) {
    if (!window.confirm(`Delete ${target.email}?`)) return;
    setError(null);
    try {
      await deleteUser(target.id);
      await load();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Delete failed");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Users</h1>
        <p className="mt-1 text-sm text-slate-500">
          Everyone shares the same planner data. Only admins can manage accounts.
        </p>
      </div>

      <form
        className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4"
        onSubmit={handleCreate}
      >
        <div>
          <label htmlFor="new-email" className="block text-sm font-medium">
            Email
          </label>
          <input
            id="new-email"
            type="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label htmlFor="new-password" className="block text-sm font-medium">
            Password
          </label>
          <input
            id="new-password"
            type="password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="mt-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <label className="flex items-center gap-2 pb-2 text-sm">
          <input
            type="checkbox"
            checked={isSuperuser}
            onChange={(event) => setIsSuperuser(event.target.checked)}
          />
          Admin
        </label>
        <button
          type="submit"
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white"
        >
          Add user
        </button>
      </form>

      {error ? (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      ) : null}

      {isLoading ? (
        <p className="text-sm text-slate-500">Loading...</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-slate-500">
              <tr>
                <th className="px-4 py-2 font-medium">Email</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 font-medium">Role</th>
                <th className="px-4 py-2 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((target) => {
                const isSelf = target.id === me?.id;
                return (
                  <tr key={target.id} className="border-b border-slate-100 last:border-0">
                    <td className="px-4 py-2">{target.email}</td>
                    <td className="px-4 py-2">
                      {target.is_active ? "Active" : "Inactive"}
                    </td>
                    <td className="px-4 py-2">{target.is_superuser ? "Admin" : "User"}</td>
                    <td className="px-4 py-2">
                      <div className="flex flex-wrap items-center gap-2">
                        {!isSelf ? (
                          <>
                            <button
                              type="button"
                              className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-100"
                              onClick={() => void handleToggle(target, "is_superuser")}
                            >
                              {target.is_superuser ? "Make user" : "Make admin"}
                            </button>
                            <button
                              type="button"
                              className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-100"
                              onClick={() => void handleToggle(target, "is_active")}
                            >
                              {target.is_active ? "Deactivate" : "Activate"}
                            </button>
                            <button
                              type="button"
                              className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-100"
                              onClick={() =>
                                setResetFor(resetFor === target.id ? null : target.id)
                              }
                            >
                              Reset password
                            </button>
                            <button
                              type="button"
                              className="rounded border border-red-300 px-2 py-1 text-xs text-red-700 hover:bg-red-50"
                              onClick={() => void handleDelete(target)}
                            >
                              Delete
                            </button>
                          </>
                        ) : (
                          <span className="text-xs text-slate-400">You</span>
                        )}
                      </div>
                      {resetFor === target.id ? (
                        <form
                          className="mt-2 flex items-center gap-2"
                          onSubmit={(event) => void handleResetPassword(event, target.id)}
                        >
                          <input
                            type="password"
                            required
                            placeholder="New password"
                            value={newPassword}
                            onChange={(event) => setNewPassword(event.target.value)}
                            className="rounded-md border border-slate-300 px-2 py-1 text-xs"
                          />
                          <button
                            type="submit"
                            className="rounded-md bg-slate-900 px-2 py-1 text-xs text-white"
                          >
                            Save
                          </button>
                        </form>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function AdminUsersPage() {
  return (
    <RequireAuth>
      <AdminUsers />
    </RequireAuth>
  );
}
