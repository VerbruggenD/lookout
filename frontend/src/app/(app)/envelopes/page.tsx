"use client";

import { useState } from "react";
import { RequireAuth } from "@/components/require-auth";
import { Loading, LockIcon, Modal } from "@/components/bits";
import { Waterfall } from "@/components/charts";
import { NewEnvelopeDialog } from "@/components/envelope-dialog";
import {
  createTransfer,
  deleteEnvelope,
  fetchProjection,
  reorderEnvelopes,
  updateEnvelope,
  type Envelope,
  type EnvelopeUpdate,
} from "@/lib/api";
import { centsToEuroInput, parseEuroToCents } from "@/lib/money";
import {
  formatBp,
  formatEuro,
  goalEndLabel,
  KIND_LABEL,
  monthLong,
  parsePercentToBp,
  ruleLabel,
  startLabel,
} from "@/lib/plan";
import { attempt, useLoad } from "@/lib/use-load";

const load = () => fetchProjection(36);

export default function EnvelopesPage() {
  return (
    <RequireAuth>
      <Envelopes />
    </RequireAuth>
  );
}

function Envelopes() {
  const { data, error, reload } = useLoad(load);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Envelope | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  if (!data) return <Loading error={error} />;

  const list = data.envelopes.filter((e) => e.kind !== "buffer");
  const buffer = data.envelopes.find((e) => e.kind === "buffer");
  const next = data.months.find((m) => !m.actual);

  async function move(index: number, by: number) {
    const ids = list.map((e) => e.id);
    const [id] = ids.splice(index, 1);
    ids.splice(index + by, 0, id);
    if (await attempt(() => reorderEnvelopes(ids), setActionError)) reload();
  }

  async function remove(envelope: Envelope) {
    const message =
      envelope.balance_cents !== 0
        ? `Remove ${envelope.name}? Its ${formatEuro(envelope.balance_cents)} moves to Buffer.`
        : `Remove ${envelope.name}?`;
    if (!window.confirm(message)) return;
    if (await attempt(() => deleteEnvelope(envelope.id), setActionError)) reload();
  }

  return (
    <>
      <div className="spread">
        <h1>Envelopes</h1>
        <button type="button" className="primary" onClick={() => setAdding(true)}>
          + Envelope
        </button>
      </div>

      <div className="grid2" style={{ alignItems: "start" }}>
        <section className="panel">
          <h2>Priority</h2>
          <p className="small mute">Top first. Locked envelopes are always paid before the others.</p>
          {list.length === 0 && <p className="mute">No envelopes yet.</p>}
          {list.map((e, i) => (
            <div className="env" key={e.id}>
              <span className="bar" style={{ background: e.color }} />
              <div>
                <div className="name">
                  {e.name}
                  {e.locked && <LockIcon />}
                </div>
                <div className="small mute">
                  {KIND_LABEL[e.kind]} · {ruleLabel(e)}
                </div>
                {startLabel(e, data.current_month, data.month_start_day) && (
                  <div className="small mute">{startLabel(e, data.current_month, data.month_start_day)}</div>
                )}
                {goalEndLabel(e, data.current_month, data.month_start_day) && (
                  <div className="small mute">{goalEndLabel(e, data.current_month, data.month_start_day)}</div>
                )}
              </div>
              <div className="num" style={{ color: e.balance_cents < 0 ? "var(--hot)" : undefined }}>
                {formatEuro(e.balance_cents)}
              </div>
              <div className="acts">
                <button type="button" className="ghost icon" aria-label={`Move ${e.name} up`} disabled={i === 0} onClick={() => void move(i, -1)}>
                  ↑
                </button>
                <button type="button" className="ghost icon" aria-label={`Move ${e.name} down`} disabled={i === list.length - 1} onClick={() => void move(i, 1)}>
                  ↓
                </button>
                <button type="button" className="ghost icon" aria-label={`Edit ${e.name}`} onClick={() => setEditing(e)}>
                  ✎
                </button>
                <button type="button" className="ghost icon" aria-label={`Remove ${e.name}`} onClick={() => void remove(e)}>
                  ✕
                </button>
              </div>
            </div>
          ))}
          {buffer && (
            <div className="env">
              <span className="bar" style={{ background: buffer.color }} />
              <div>
                <div className="name">{buffer.name}</div>
                <div className="small mute">Takes what is left over</div>
              </div>
              <div className="num">{formatEuro(buffer.balance_cents)}</div>
              <div className="acts">
                <button type="button" className="ghost icon" aria-label="Edit Buffer" onClick={() => setEditing(buffer)}>
                  ✎
                </button>
              </div>
            </div>
          )}
          {actionError && <p className="error" role="alert">{actionError}</p>}
        </section>

        <div className="page" style={{ padding: 0 }}>
          {next && (
            <section className="panel">
              <h2>{monthLong(next.month)}</h2>
              <p className="small mute">How {formatEuro(next.savings_cents)} of savings flows down the list.</p>
              <Waterfall month={next} envelopes={data.envelopes} />
            </section>
          )}
          <Transfer envelopes={data.envelopes} onDone={reload} />
        </div>
      </div>

      {adding && (
        <NewEnvelopeDialog
          plan={data}
          envelopes={data.envelopes}
          firstMonth={data.first_month}
          onClose={() => setAdding(false)}
          onCreated={() => {
            setAdding(false);
            reload();
          }}
        />
      )}
      {editing && (
        <EditDialog
          envelope={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            reload();
          }}
        />
      )}
    </>
  );
}

function Transfer({ envelopes, onDone }: { envelopes: Envelope[]; onDone: () => void }) {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [amount, setAmount] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const cents = parseEuroToCents(amount);
    if (!from || !to || !cents || cents <= 0) return setError("Choose two envelopes and an amount");
    if (await attempt(() => createTransfer(Number(from), Number(to), cents), setError)) {
      setDone(`Moved ${formatEuro(cents)}`);
      setAmount("");
      onDone();
    }
  }

  return (
    <section className="panel">
      <h2>Move money</h2>
      <form className="form inline" onSubmit={(e) => void submit(e)}>
        <label className="field">
          From
          <select id="tr-from" value={from} onChange={(e) => setFrom(e.target.value)}>
            <option value="">Choose…</option>
            {envelopes.map((e) => (
              <option key={e.id} value={e.id}>
                {e.name} ({formatEuro(e.balance_cents)})
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          To
          <select id="tr-to" value={to} onChange={(e) => setTo(e.target.value)}>
            <option value="">Choose…</option>
            {envelopes.map((e) => (
              <option key={e.id} value={e.id}>
                {e.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Amount (€)
          <input id="tr-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <button type="submit">Move</button>
      </form>
      {error && <p className="error">{error}</p>}
      {done && !error && <p className="ok">{done}</p>}
    </section>
  );
}

function EditDialog({ envelope, onClose, onSaved }: { envelope: Envelope; onClose: () => void; onSaved: () => void }) {
  const isBuffer = envelope.kind === "buffer";
  const [name, setName] = useState(envelope.name);
  const [color, setColor] = useState(envelope.color);
  const [value, setValue] = useState(
    envelope.rule_mode === "percent" ? formatBp(envelope.rule_value).replace("%", "") : centsToEuroInput(envelope.rule_value),
  );
  const [target, setTarget] = useState(envelope.target_cents ? centsToEuroInput(envelope.target_cents) : "");
  const [startDate, setStartDate] = useState(envelope.start_date ?? "");
  const [payMonthly, setPayMonthly] = useState(envelope.spend_monthly);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    const update: EnvelopeUpdate = { name: name.trim(), color };
    if (envelope.kind === "fixed_costs") update.spend_monthly = payMonthly;
    if (!isBuffer) {
      if (startDate && envelope.target_date && startDate > envelope.target_date) {
        return setError("Start saving before the goal date");
      }
      update.start_date = startDate || null;
    }
    if (!isBuffer && envelope.rule_mode === "fixed") {
      // Fixed costs need an amount; a goal or purchase may save nothing monthly.
      const cents = value.trim() ? parseEuroToCents(value) : 0;
      if (cents === null || cents < 0 || (envelope.kind === "fixed_costs" && cents === 0)) {
        return setError("Enter the monthly amount");
      }
      update.rule_value = cents;
    }
    if (envelope.rule_mode === "percent") {
      const bp = parsePercentToBp(value);
      if (!bp) return setError("Enter a percentage between 0.01 and 100");
      update.rule_value = bp;
    }
    if (!isBuffer && envelope.kind !== "fixed_costs" && target) {
      const cents = parseEuroToCents(target);
      if (!cents || cents <= 0) return setError("The target is not a valid amount");
      update.target_cents = cents;
    }
    if (await attempt(() => updateEnvelope(envelope.id, update), setError)) onSaved();
  }

  return (
    <Modal title={`Edit ${envelope.name}`} onClose={onClose}>
      <div className="form">
        <div className="form inline">
          <label className="field">
            Name
            <input id="ed-name" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="field">
            Colour
            <input id="ed-color" type="color" value={color} onChange={(e) => setColor(e.target.value)} />
          </label>
        </div>
        {!isBuffer && envelope.rule_mode !== "remainder" && (
          <label className="field">
            {envelope.rule_mode === "percent" ? "Share of free savings (%)" : "Per month (€)"}
            <input id="ed-value" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
          </label>
        )}
        {!isBuffer && envelope.kind !== "fixed_costs" && (
          <label className="field">
            Target (€)
            <input id="ed-target" inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} />
          </label>
        )}
        {!isBuffer && (
          <label className="field">
            Start saving on (optional)
            <input id="ed-start" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </label>
        )}
        {envelope.kind === "fixed_costs" && (
          <label className="row">
            <input id="ed-monthly" type="checkbox" checked={payMonthly} onChange={(e) => setPayMonthly(e.target.checked)} />
            Paid every month (a loan or rent): nothing builds up
          </label>
        )}
        <p className="small mute">
          To put money in or take it out, use Move money: it always comes from or goes to another envelope.
        </p>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="spread">
        <button type="button" onClick={onClose}>
          Cancel
        </button>
        <button type="button" className="primary" onClick={() => void save()}>
          Save
        </button>
      </div>
    </Modal>
  );
}
