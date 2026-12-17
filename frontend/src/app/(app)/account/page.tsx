"use client";

import { FormEvent, useState } from "react";
import { RequireAuth } from "@/components/require-auth";
import { useAuth } from "@/components/auth-provider";
import { updateMe, type UserUpdateInput } from "@/lib/api";

function AccountForm() {
  const { user, refresh } = useAuth();
  const [email, setEmail] = useState(user?.email ?? "");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage(null);
    setError(null);
    const payload: UserUpdateInput = {};
    if (email !== user?.email) payload.email = email;
    if (password) payload.password = password;
    if (Object.keys(payload).length === 0) {
      setMessage("Nothing to update.");
      return;
    }
    setIsSubmitting(true);
    try {
      await updateMe(payload);
      await refresh();
      setPassword("");
      setMessage("Account updated.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Update failed");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="max-w-md rounded-xl border border-slate-200 bg-white p-6">
      <h1 className="text-xl font-semibold">Account</h1>
      <p className="mt-1 text-sm text-slate-500">
        Change your login email or password.
      </p>
      <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
        <div>
          <label htmlFor="account-email" className="block text-sm font-medium">
            Email address
          </label>
          <input
            id="account-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label htmlFor="account-password" className="block text-sm font-medium">
            New password
          </label>
          <input
            id="account-password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="Leave blank to keep current password"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        {message ? <p className="text-sm text-emerald-700">{message}</p> : null}
        {error ? (
          <p role="alert" className="text-sm text-red-600">
            {error}
          </p>
        ) : null}
        <button
          type="submit"
          disabled={isSubmitting}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
        >
          {isSubmitting ? "Saving..." : "Save changes"}
        </button>
      </form>
    </div>
  );
}

export default function AccountPage() {
  return (
    <RequireAuth>
      <AccountForm />
    </RequireAuth>
  );
}
