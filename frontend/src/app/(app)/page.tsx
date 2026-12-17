"use client";

import { RequireAuth } from "@/components/require-auth";
import { useAuth } from "@/components/auth-provider";

function Dashboard() {
  const { user } = useAuth();

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6">
      <h1 className="text-xl font-semibold">Hi, {user?.email}</h1>
      <p className="mt-2 text-sm text-slate-600">
        You are logged in{user?.is_superuser ? " as the planner admin" : ""}. Accounts,
        forecasts and goals will appear here.
      </p>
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
