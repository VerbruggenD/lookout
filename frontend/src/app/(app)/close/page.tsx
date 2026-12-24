"use client";

import { useState } from "react";
import Link from "next/link";
import { RequireAuth } from "@/components/require-auth";
import { Loading, LockIcon } from "@/components/bits";
import {
  createClose,
  createRealAccount,
  fetchClosePreview,
  fetchCloses,
  fetchProjection,
  fetchRealAccounts,
  undoLatestClose,
  updateEnvelope,
  type ClosePreview,
  type Envelope,
  type MonthClose,
  type RealAccount,
} from "@/lib/api";
import { centsToEuroInput, parseEuroToCents } from "@/lib/money";
import {
  formatEuro,
  formatSigned,
  fromLowestPriority,
  leftToAssign,
  closeDayLabel,
  monthLong,
  periodLabel,
  spreadEvenly,
  startingPoint,
  type Changes,
} from "@/lib/plan";
import { attempt, useLoad } from "@/lib/use-load";

const load = async () => {
  const [projection, accounts, closes] = await Promise.all([fetchProjection(1), fetchRealAccounts(), fetchCloses()]);
  const month = projection.first_month;
  const preview = month < projection.current_month ? await fetchClosePreview(month.slice(0, 7)) : null;
  return { projection, accounts, closes, preview };
};

export default function ClosePage() {
  return (
    <RequireAuth>
      <Close />
    </RequireAuth>
  );
}

function Close() {
  const { data, error, reload } = useLoad(load);
  const [done, setDone] = useState<string | null>(null);
  if (!data) return <Loading error={error} />;
  const { projection, accounts, closes, preview } = data;

  return (
    <>
      <h1>Month close</h1>
      {done && <p className="ok" role="status">{done}</p>}
      {closes.length === 0 && (
        <StartingPoint
          envelopes={projection.envelopes}
          accounts={accounts.filter((a) => a.is_active)}
          onChanged={reload}
          onSaved={(text) => {
            setDone(text);
            reload();
          }}
        />
      )}
      {preview ? (
        <Wizard
          key={preview.month}
          preview={preview}
          startDay={projection.month_start_day}
          envelopes={projection.envelopes}
          accounts={accounts.filter((a) => a.is_active)}
          lastClose={closes[0]}
          onAccountAdded={reload}
          onClosed={(text) => {
            setDone(text);
            reload();
          }}
        />
      ) : (
        <section className="panel empty">
          <h2>All caught up</h2>
          <p className="mute">
            {periodLabel(projection.first_month, projection.month_start_day)} can be closed on{" "}
            {closeDayLabel(projection.first_month, projection.month_start_day)}.
          </p>
        </section>
      )}
      <History closes={closes} onUndone={() => { setDone("Latest close undone."); reload(); }} />
    </>
  );
}

function StartingPoint({
  envelopes,
  accounts,
  onChanged,
  onSaved,
}: {
  envelopes: Envelope[];
  accounts: RealAccount[];
  onChanged: () => void;
  onSaved: (text: string) => void;
}) {
  const [balances, setBalances] = useState<Record<number, string>>({});
  const [newAccount, setNewAccount] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const buffer = envelopes.find((e) => e.kind === "buffer");
  const others = envelopes.filter((e) => e.kind !== "buffer");
  const point = startingPoint(
    accounts.map((a) => parseEuroToCents(balances[a.id] ?? "")),
    envelopes,
  );
  const { ready, overCommitted } = point;
  const total = point.totalCents;
  const inEnvelopes = point.inEnvelopesCents;
  const toBuffer = point.toBufferCents;

  async function addAccount() {
    if (!newAccount.trim()) return;
    if (await attempt(() => createRealAccount(newAccount.trim()), setError)) {
      setNewAccount("");
      onChanged();
    }
  }

  async function save() {
    if (!buffer || !ready || overCommitted) return;
    setBusy(true);
    const ok = await attempt(
      () => updateEnvelope(buffer.id, { opening_balance_cents: point.bufferOpeningCents }),
      setError,
    );
    setBusy(false);
    if (ok) onSaved(`Starting point set: ${formatEuro(total)} in the bank, ${formatEuro(toBuffer)} in Buffer.`);
  }

  return (
    <section className="panel form">
      <h2>Starting point</h2>
      <p className="small mute">
        Enter what is in your bank accounts today. Money already in envelopes counts first; the rest goes to Buffer. From
        the first month close on, the close keeps this up to date.
      </p>
      {accounts.map((a) => (
        <label key={a.id} className="field">
          {a.name} (€)
          <input
            id={`start-${a.id}`}
            inputMode="decimal"
            value={balances[a.id] ?? ""}
            onChange={(e) => setBalances({ ...balances, [a.id]: e.target.value })}
            placeholder="0"
          />
        </label>
      ))}
      <div className="row">
        <input
          id="start-new-account"
          aria-label="New bank account"
          value={newAccount}
          onChange={(e) => setNewAccount(e.target.value)}
          placeholder={accounts.length ? "Another bank account" : "First bank account, e.g. Current account"}
        />
        <button type="button" onClick={() => void addAccount()} disabled={!newAccount.trim()}>
          Add account
        </button>
      </div>
      {ready && (
        <>
          <div className="seg" style={{ height: 30 }} aria-hidden="true">
            {others
              .filter((e) => e.balance_cents > 0)
              .map((e) => (
                <div key={e.id} style={{ flex: e.balance_cents, background: e.color }} title={e.name} />
              ))}
            {toBuffer > 0 && buffer && <div style={{ flex: toBuffer, background: buffer.color }} title="Buffer" />}
          </div>
          <p className="small">
            <b>{formatEuro(total)}</b> in the bank = <b>{formatEuro(inEnvelopes)}</b> already in envelopes +{" "}
            <b>{formatEuro(toBuffer)}</b> to Buffer
          </p>
          {overCommitted && (
            <p className="error" role="alert">
              Your envelopes hold {formatEuro(inEnvelopes)}, more than the {formatEuro(total)} in the bank. Lower an
              envelope&apos;s starting amount first.
            </p>
          )}
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <button type="button" className="primary" disabled={!ready || overCommitted || busy} onClick={() => void save()}>
          Set starting point
        </button>
      </div>
    </section>
  );
}

type Spent = { key: string; envelopeId: number; plannedItemId: number | null; title: string; amount: string; ticked: boolean };

function Wizard({
  preview,
  startDay,
  envelopes,
  accounts,
  lastClose,
  onAccountAdded,
  onClosed,
}: {
  preview: ClosePreview;
  startDay: number;
  envelopes: Envelope[];
  accounts: RealAccount[];
  lastClose?: MonthClose;
  onAccountAdded: () => void;
  onClosed: (text: string) => void;
}) {
  const last = new Map(lastClose?.balances.map((b) => [b.real_account_id, b.balance_cents]));
  const [balances, setBalances] = useState<Record<number, string>>(() =>
    Object.fromEntries(accounts.map((a) => [a.id, last.has(a.id) ? centsToEuroInput(last.get(a.id)!) : ""])),
  );
  const [spent, setSpent] = useState<Spent[]>(() =>
    preview.planned_expenses.map((p) => ({
      key: p.planned_item_id === null ? `e${p.envelope_id}` : `p${p.planned_item_id}`,
      envelopeId: p.envelope_id,
      plannedItemId: p.planned_item_id,
      title: p.title,
      amount: centsToEuroInput(p.amount_cents),
      ticked: true,
    })),
  );
  const [changes, setChanges] = useState<Changes>({});
  const [newAccount, setNewAccount] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const byId = Object.fromEntries(envelopes.map((e) => [e.id, e]));
  const parsedBalances = accounts.map((a) => parseEuroToCents(balances[a.id] ?? ""));
  const balancesReady = accounts.length > 0 && parsedBalances.every((v) => v !== null);
  const actual = parsedBalances.reduce<number>((sum, v) => sum + (v ?? 0), 0);
  const ticked = spent.filter((s) => s.ticked).map((s) => ({ ...s, cents: parseEuroToCents(s.amount) ?? 0 }));
  const plannedTotal =
    preview.envelopes.reduce((sum, e) => sum + e.start_cents + e.income_cents + e.allocated_cents, 0) -
    ticked.reduce((sum, s) => sum + s.cents, 0);
  const difference = actual - plannedTotal;
  const small = Math.abs(difference) <= preview.auto_buffer_limit_cents;
  const after: Record<number, number> = {};
  for (const e of preview.envelopes) after[e.envelope_id] = e.start_cents + e.income_cents + e.allocated_cents;
  for (const s of ticked) after[s.envelopeId] = (after[s.envelopeId] ?? 0) - s.cents;
  const flexible = envelopes
    .filter((e) => !e.locked)
    .sort((a, b) => a.priority - b.priority)
    .map((e) => ({ ...e, balance_cents: after[e.id] ?? 0 }));
  const left = leftToAssign(difference, changes);
  const buffer = envelopes.find((e) => e.kind === "buffer");

  async function addAccount() {
    if (!newAccount.trim()) return;
    if (await attempt(() => createRealAccount(newAccount.trim()), setError)) {
      setNewAccount("");
      onAccountAdded();
    }
  }

  async function confirm() {
    const adjustments = small
      ? []
      : Object.entries(changes)
          .map(([id, amount]) => ({ envelope_id: Number(id), amount_cents: amount }))
          .filter((a) => a.amount_cents !== 0);
    if (!small && left !== 0 && buffer) adjustments.push({ envelope_id: buffer.id, amount_cents: left });
    setBusy(true);
    const ok = await attempt(
      () =>
        createClose({
          month: preview.month,
          balances: accounts.map((a, i) => ({ real_account_id: a.id, balance_cents: parsedBalances[i] ?? 0 })),
          spent: ticked
            .filter((s) => s.cents > 0)
            .map((s) => ({ envelope_id: s.envelopeId, amount_cents: s.cents, planned_item_id: s.plannedItemId, note: s.plannedItemId ? null : s.title })),
          adjustments,
        }),
      setError,
    );
    setBusy(false);
    if (ok) onClosed(`${monthLong(preview.month)} is closed.`);
  }

  return (
    <div className="grid2" style={{ alignItems: "start" }}>
      <section className="panel form">
        <h2>1 · Bank balances</h2>
        <p className="small mute">
          {periodLabel(preview.month, startDay)}. Enter the balances on {closeDayLabel(preview.month, startDay)}, after both
          pay days.
        </p>
        {accounts.map((a) => (
          <label className="field" key={a.id}>
            {a.name} (€)
            <input id={`bal-${a.id}`} inputMode="decimal" value={balances[a.id] ?? ""} onChange={(e) => setBalances({ ...balances, [a.id]: e.target.value })} />
          </label>
        ))}
        <div className="row">
          <input id="new-account" aria-label="New bank account" placeholder="Add a bank account" value={newAccount} onChange={(e) => setNewAccount(e.target.value)} style={{ flex: 1 }} />
          <button type="button" onClick={() => void addAccount()}>Add</button>
        </div>
        {balancesReady && (
          <p>
            Total <b>{formatEuro(actual)}</b>
          </p>
        )}

        <h2 style={{ marginTop: 12 }}>2 · Big expenses</h2>
        <p className="small mute">Tick what really happened and fix the amount. Day-to-day spending is not listed.</p>
        {spent.length === 0 && <p className="mute small">Nothing planned this month.</p>}
        {spent.map((s, i) => (
          <div className="row" key={s.key}>
            <input type="checkbox" id={`sp-${s.key}`} checked={s.ticked} onChange={(e) => setSpent(spent.map((x, j) => (j === i ? { ...x, ticked: e.target.checked } : x)))} />
            <label htmlFor={`sp-${s.key}`} style={{ flex: 1 }}>
              <span className="dot" style={{ background: byId[s.envelopeId]?.color, marginRight: 6 }} />
              {s.title} <span className="mute small">· {byId[s.envelopeId]?.name}</span>
            </label>
            <input aria-label={`${s.title} amount`} inputMode="decimal" value={s.amount} onChange={(e) => setSpent(spent.map((x, j) => (j === i ? { ...x, amount: e.target.value } : x)))} style={{ width: "7.5em" }} />
          </div>
        ))}
        <ExtraExpense envelopes={envelopes} onAdd={(row) => setSpent([...spent, row])} />
      </section>

      <section className="panel form" aria-live="polite">
        <h2>3 · Difference</h2>
        {!balancesReady ? (
          <p className="mute">Enter every bank balance first.</p>
        ) : (
          <>
            <div className="row" style={{ alignItems: "baseline" }}>
              <span className="big" style={{ color: small ? "var(--ok)" : "var(--hot)" }}>{formatSigned(difference)}</span>
              <span className="small mute">actual {formatEuro(actual)} vs planned {formatEuro(plannedTotal)}</span>
            </div>
            {small ? (
              <p>{difference === 0 ? "Exactly as planned." : `${formatSigned(difference)} goes to Buffer.`}</p>
            ) : (
              <Sliders
                difference={difference}
                envelopes={envelopes}
                flexible={flexible}
                after={after}
                changes={changes}
                setChanges={setChanges}
                left={left}
              />
            )}
            {error && <p className="error" role="alert">{error}</p>}
            <button type="button" className="primary" disabled={busy || (!small && Math.abs(left) >= 100)} onClick={() => void confirm()}>
              Confirm and lock {monthLong(preview.month)}
            </button>
          </>
        )}
      </section>
    </div>
  );
}

function ExtraExpense({ envelopes, onAdd }: { envelopes: Envelope[]; onAdd: (row: Spent) => void }) {
  const [envelope, setEnvelope] = useState("");
  const [title, setTitle] = useState("");
  const [amount, setAmount] = useState("");
  return (
    <div className="form inline">
      <label className="field">
        Unplanned
        <input id="ex-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Car repair" />
      </label>
      <label className="field">
        From
        <select id="ex-envelope" value={envelope} onChange={(e) => setEnvelope(e.target.value)}>
          <option value="">Choose…</option>
          {envelopes.map((e) => (
            <option key={e.id} value={e.id}>{e.name}</option>
          ))}
        </select>
      </label>
      <label className="field">
        €
        <input id="ex-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
      </label>
      <button
        type="button"
        disabled={!envelope || !title.trim() || !parseEuroToCents(amount)}
        onClick={() => {
          onAdd({ key: `x${Date.now()}`, envelopeId: Number(envelope), plannedItemId: null, title: title.trim(), amount, ticked: true });
          setTitle("");
          setAmount("");
        }}
      >
        Add
      </button>
    </div>
  );
}

function Sliders({
  difference,
  envelopes,
  flexible,
  after,
  changes,
  setChanges,
  left,
}: {
  difference: number;
  envelopes: Envelope[];
  flexible: Envelope[];
  after: Record<number, number>;
  changes: Changes;
  setChanges: (c: Changes) => void;
  left: number;
}) {
  const reach = Math.max(Math.abs(difference), 10_000);
  const locked = envelopes.filter((e) => e.locked);
  return (
    <div>
      <p className={Math.abs(left) < 100 ? "ok" : "error"}>
        {Math.abs(left) < 100 ? "Left to assign: €0 · balanced" : `Left to assign: ${formatSigned(left)}`}
      </p>
      {locked.map((e) => (
        <div className="sl locked" key={e.id}>
          <span>
            <span className="dot" style={{ background: e.color, marginRight: 6 }} />
            {e.name}
            <LockIcon />
          </span>
          <input type="range" disabled aria-label={`${e.name} (locked)`} min={-1} max={1} value={0} readOnly />
          <span className="num">
            {formatEuro(after[e.id] ?? 0)}
            <small>locked</small>
          </span>
        </div>
      ))}
      {flexible.map((e) => {
        const change = changes[e.id] ?? 0;
        const min = -Math.max(reach, Math.max(0, after[e.id] ?? 0));
        return (
          <div className="sl" key={e.id}>
            <label htmlFor={`sl-${e.id}`}>
              <span className="dot" style={{ background: e.color, marginRight: 6 }} />
              {e.name}
            </label>
            <input
              id={`sl-${e.id}`}
              type="range"
              min={Math.round(min / 100)}
              max={Math.round(reach / 100)}
              step={1}
              value={Math.round(change / 100)}
              aria-valuetext={formatSigned(change)}
              onChange={(ev) => setChanges({ ...changes, [e.id]: Number(ev.target.value) * 100 })}
            />
            <span className="num">
              {formatEuro((after[e.id] ?? 0) + change)}
              <small>{formatSigned(change)}</small>
            </span>
          </div>
        );
      })}
      <div className="row" style={{ marginTop: 10 }}>
        <button type="button" onClick={() => setChanges(fromLowestPriority(difference, flexible))}>
          Lowest priority first
        </button>
        <button type="button" onClick={() => setChanges(spreadEvenly(difference, flexible.map((e) => e.id)))}>
          Spread evenly
        </button>
        <button type="button" className="ghost" onClick={() => setChanges({})}>
          Reset
        </button>
      </div>
    </div>
  );
}

function History({ closes, onUndone }: { closes: MonthClose[]; onUndone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  if (closes.length === 0) {
    return (
      <p className="small mute">
        No closed months yet. Bank accounts can also be managed in <Link href="/settings">Settings</Link>.
      </p>
    );
  }
  return (
    <section className="panel scroll">
      <div className="spread">
        <h2>Closed months</h2>
        <button
          type="button"
          onClick={async () => {
            if (!window.confirm(`Undo the close of ${monthLong(closes[0].month)}?`)) return;
            if (await attempt(undoLatestClose, setError)) onUndone();
          }}
        >
          Undo {monthLong(closes[0].month)}
        </button>
      </div>
      <table>
        <thead>
          <tr>
            <th>Month</th>
            <th className="n">Planned</th>
            <th className="n">Actual</th>
            <th className="n">Difference</th>
          </tr>
        </thead>
        <tbody>
          {closes.map((c) => (
            <tr key={c.id}>
              <td>{monthLong(c.month)}</td>
              <td className="n">{formatEuro(c.planned_total_cents)}</td>
              <td className="n">{formatEuro(c.actual_total_cents)}</td>
              <td className="n" style={{ color: c.difference_cents < 0 ? "var(--hot)" : "var(--ok)" }}>
                {formatSigned(c.difference_cents)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {error && <p className="error">{error}</p>}
    </section>
  );
}
