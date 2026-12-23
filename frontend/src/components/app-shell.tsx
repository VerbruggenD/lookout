"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/components/auth-provider";

const LINKS = [
  { href: "/", label: "Dashboard" },
  { href: "/envelopes", label: "Envelopes" },
  { href: "/agenda", label: "Agenda" },
  { href: "/close", label: "Month close" },
  { href: "/settings", label: "Settings" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading, logout } = useAuth();
  const pathname = usePathname();
  const signedIn = !isLoading && user !== null;

  return (
    <>
      <header className="top">
        <div className="wrap">
          <Link href="/" className="brand">
            Lookout
          </Link>
          {signedIn ? (
            <nav className="nav" aria-label="Main">
              {LINKS.map((link) => (
                <Link
                  key={link.href}
                  href={link.href}
                  className={pathname === link.href ? "on" : undefined}
                  aria-current={pathname === link.href ? "page" : undefined}
                >
                  {link.label}
                </Link>
              ))}
            </nav>
          ) : (
            <span style={{ flex: 1 }} />
          )}
          {signedIn ? (
            <button type="button" className="ghost small" onClick={() => void logout()}>
              Log out
            </button>
          ) : (
            <Link href="/login" className="btn primary">
              Log in
            </Link>
          )}
        </div>
      </header>
      <main className="wrap page">{children}</main>
    </>
  );
}
