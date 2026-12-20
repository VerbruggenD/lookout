"use client";

import Link from "next/link";
import { useAuth } from "@/components/auth-provider";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading, logout } = useAuth();
  const showAuthenticated = !isLoading && user !== null;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4">
          <div className="flex items-center gap-6">
            <Link href="/" className="text-lg font-semibold tracking-tight">
              Lookout
            </Link>
            {showAuthenticated ? (
              <nav className="flex items-center gap-4 text-sm text-slate-600">
                <Link href="/" className="hover:text-slate-900">
                  Dashboard
                </Link>
                <Link href="/accounts" className="hover:text-slate-900">
                  Accounts
                </Link>
                <Link href="/pots" className="hover:text-slate-900">
                  Pots
                </Link>
                <Link href="/allocation-rules" className="hover:text-slate-900">
                  Allocation rules
                </Link>
                <Link href="/forecast" className="hover:text-slate-900">
                  Forecast
                </Link>
                {user.is_superuser ? (
                  <Link href="/admin/users" className="hover:text-slate-900">
                    Admin
                  </Link>
                ) : null}
                <Link href="/account" className="hover:text-slate-900">
                  Account
                </Link>
              </nav>
            ) : null}
          </div>
          <nav className="flex items-center gap-4 text-sm">
            {showAuthenticated ? (
              <>
                <span className="hidden text-slate-500 sm:inline">{user.email}</span>
                <button
                  type="button"
                  className="rounded-md border border-slate-300 px-3 py-1 hover:bg-slate-100"
                  onClick={() => void logout()}
                >
                  Log out
                </button>
              </>
            ) : (
              <Link href="/login" className="rounded-md bg-slate-900 px-3 py-1 text-white">
                Log in
              </Link>
            )}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-8">{children}</main>
    </div>
  );
}
