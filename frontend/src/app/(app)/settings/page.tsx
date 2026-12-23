"use client";

import { useState } from "react";
import Link from "next/link";
import { RequireAuth } from "@/components/require-auth";
import { useAuth } from "@/components/auth-provider";
import { Loading } from "@/components/bits";
import {
  createPerson,
  createRealAccount,
  deletePerson,
  deleteRealAccount,
  fetchPeople,
  fetchRealAccounts,
  updatePerson,
  updateRealAccount,
  type Person,
  type RealAccount,
} from "@/lib/api";
import { centsToEuroInput, parseEuroToCents } from "@/lib/money";
import { formatBp, formatEuro, parsePercentToBp } from "@/lib/plan";
import { attempt, useLoad } from "@/lib/use-load";

const load = () => Promise.all([fetchPeople(), fetchRealAccounts()]);

export default function SettingsPage() {
  return (
    <RequireAuth>
      <Settings />
    </RequireAuth>
  );
}

function Settings() {
  const { user } = useAuth();
  const { data, error, reload } = useLoad(load);
  if (!data) return <Loading error={error} />;
  const [people, accounts] = data;
  const saved = people.reduce((sum, p) => sum + Math.floor((p.net_income_cents * p.save_bp) / 10000), 0);
  const dayToDay = people.reduce((sum, p) => sum + p.net_income_cents, 0) - saved;

  return (
    <>
      <h1>Settings</h1>
      <section className="panel form">
        <div className="spread">
          <h2>Incomes</h2>
          <div className="figs">
            <div>
              <b>{formatEuro(saved)}</b>
              <span>saved per month</span>
            </div>
            <div>
              <b>{formatEuro(dayToDay)}</b>
              <span>day-to-day, not tracked</span>
            </div>
          </div>
        </div>
        {people.map((p) => (
          <PersonRow key={p.id} person={p} onDone={reload} />
        ))}
        <PersonRow onDone={reload} />
      </section>

      <section className="panel form">
        <h2>Bank accounts</h2>
        <p className="small mute">Only used to enter balances at the month close.</p>
        {accounts.map((a) => (
          <AccountRow key={a.id} account={a} onDone={reload} />
        ))}
        <AccountRow onDone={reload} />
      </section>

      <section className="panel row">
        <Link href="/account" className="btn">
          My login
        </Link>
        {user?.is_superuser && (
          <Link href="/admin/users" className="btn">
            Users
          </Link>
        )}
      </section>
    </>
  );
}

function PersonRow({ person, onDone }: { person?: Person; onDone: () => void }) {
  const [name, setName] = useState(person?.name ?? "");
  const [income, setIncome] = useState(person ? centsToEuroInput(person.net_income_cents) : "");
  const [save, setSave] = useState(person ? formatBp(person.save_bp).replace("%", "") : "");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const cents = parseEuroToCents(income);
    const bp = parsePercentToBp(save);
    if (!name.trim() || cents === null || cents < 0 || bp === null) {
      return setError("Enter a name, the net monthly income and a save % between 0 and 100");
    }
    const input = { name: name.trim(), net_income_cents: cents, save_bp: bp };
    const ok = await attempt(() => (person ? updatePerson(person.id, input) : createPerson(input)), setError);
    if (ok) {
      setSaved(true);
      if (!person) {
        setName("");
        setIncome("");
        setSave("");
      }
      onDone();
    }
  }

  const id = person ? `p${person.id}` : "pnew";
  return (
    <form className="form inline" onSubmit={(e) => void submit(e)} onChange={() => setSaved(false)}>
      <label className="field">
        {person ? "Name" : "New person"}
        <input id={`${id}-name`} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="field">
        Net income / month (€)
        <input id={`${id}-income`} inputMode="decimal" value={income} onChange={(e) => setIncome(e.target.value)} />
      </label>
      <label className="field">
        Saved (%)
        <input id={`${id}-save`} inputMode="decimal" value={save} onChange={(e) => setSave(e.target.value)} />
      </label>
      <div className="row">
        <button type="submit" className={person ? undefined : "primary"}>
          {person ? (saved ? "Saved" : "Save") : "Add"}
        </button>
        {person && (
          <button
            type="button"
            className="ghost icon"
            aria-label={`Remove ${person.name}`}
            onClick={async () => {
              if (window.confirm(`Remove ${person.name}?`) && (await attempt(() => deletePerson(person.id), setError))) onDone();
            }}
          >
            ✕
          </button>
        )}
      </div>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

function AccountRow({ account, onDone }: { account?: RealAccount; onDone: () => void }) {
  const [name, setName] = useState(account?.name ?? "");
  const [error, setError] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) return setError("Enter a name");
    const ok = await attempt(
      () => (account ? updateRealAccount(account.id, { name: name.trim() }) : createRealAccount(name.trim())),
      setError,
    );
    if (ok) {
      if (!account) setName("");
      onDone();
    }
  }

  const id = account ? `a${account.id}` : "anew";
  return (
    <form className="row" onSubmit={(e) => void submit(e)}>
      <input
        id={`${id}-name`}
        aria-label={account ? `${account.name} name` : "New bank account"}
        placeholder="Current account"
        value={name}
        onChange={(e) => setName(e.target.value)}
        style={{ flex: 1, opacity: account && !account.is_active ? 0.5 : 1 }}
      />
      <button type="submit" className={account ? undefined : "primary"}>
        {account ? "Rename" : "Add"}
      </button>
      {account && (
        <>
          <button
            type="button"
            onClick={async () => {
              if (await attempt(() => updateRealAccount(account.id, { is_active: !account.is_active }), setError)) onDone();
            }}
          >
            {account.is_active ? "Hide" : "Show"}
          </button>
          <button
            type="button"
            className="ghost icon"
            aria-label={`Delete ${account.name}`}
            onClick={async () => {
              if (await attempt(() => deleteRealAccount(account.id), setError)) onDone();
            }}
          >
            ✕
          </button>
        </>
      )}
      {error && <p className="error">{error}</p>}
    </form>
  );
}
