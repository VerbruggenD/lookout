"use client";

import { useState } from "react";
import { HeadroomNote } from "@/components/headroom";
import { bufferHeadroom } from "@/lib/headroom";
import { RequireAuth } from "@/components/require-auth";
import { Loading, Modal } from "@/components/bits";
import {
  createMilestone,
  createPlanned,
  deleteMilestone,
  deletePlanned,
  fetchPlanned,
  fetchProjection,
  updateMilestone,
  type Direction,
  type PlannedItem,
  type Projection,
  type ProjectionMilestone,
  type Repeat,
} from "@/lib/api";
import { centsToEuroInput, parseEuroToCents } from "@/lib/money";
import { dayLabel, formatEuro, monthShort, monthsBetween, STATUS_LABEL } from "@/lib/plan";
import { attempt, useLoad } from "@/lib/use-load";

const load = () => Promise.all([fetchProjection(36), fetchPlanned()]);

const STATUS_COLOR: Record<string, string> = {
  reached: "var(--ok)",
  close: "var(--warn)",
  short: "var(--short)",
  outside: "var(--grey)",
  past: "var(--grey)",
};
const REPEAT_LABEL: Record<Repeat, string> = { none: "Once", monthly: "Monthly", yearly: "Yearly" };

export default function AgendaPage() {
  return (
    <RequireAuth>
      <Agenda />
    </RequireAuth>
  );
}

function Agenda() {
  const { data, error, reload } = useLoad(load);
  const [editing, setEditing] = useState<ProjectionMilestone | null>(null);
  if (!data) return <Loading error={error} />;
  const [projection, planned] = data;

  return (
    <>
      <div className="spread">
        <h1>Agenda</h1>
        <div className="key">
          <span><i style={{ background: "var(--ok)" }} />reached</span>
          <span><i style={{ background: "var(--warn)" }} />within 10%</span>
          <span><i style={{ background: "var(--short)" }} />short</span>
          <span><i style={{ background: "var(--grey)", borderRadius: "50%", transform: "none" }} />planned expense</span>
        </div>
      </div>
      <section className="panel scroll">
        <Lanes projection={projection} onPick={setEditing} />
      </section>
      <div className="grid2" style={{ alignItems: "start" }}>
        <AddMilestone projection={projection} onDone={reload} />
        <AddPlanned projection={projection} onDone={reload} />
      </div>
      <PlannedList projection={projection} planned={planned} onDone={reload} />
      {editing && (
        <EditMilestone
          milestone={editing}
          onClose={() => setEditing(null)}
          onDone={() => {
            setEditing(null);
            reload();
          }}
        />
      )}
    </>
  );
}

function Lanes({ projection, onPick }: { projection: Projection; onPick: (m: ProjectionMilestone) => void }) {
  const months = projection.months.filter((m) => !m.actual).map((m) => m.month);
  const first = months[0];
  const n = months.length;
  const at = (iso: string) => ((monthsBetween(first, iso) - 0.5) / n) * 100;
  const inRange = (iso: string) => monthsBetween(first, iso) >= 1 && monthsBetween(first, iso) <= n;
  const lanes = projection.envelopes.filter(
    (e) =>
      projection.milestones.some((m) => m.envelope_id === e.id) ||
      projection.expenses.some((x) => x.envelope_id === e.id),
  );
  if (lanes.length === 0) return <p className="mute">Add a milestone or a planned expense to see it here.</p>;

  return (
    <div className="lanes">
      <div className="lane" style={{ border: 0, padding: 0 }}>
        <span />
        <div className="months" style={{ "--n": n } as React.CSSProperties}>
          {months.map((m) => (
            <span key={m}>{monthShort(m)}</span>
          ))}
        </div>
      </div>
      {lanes.map((e) => (
        <div className="lane" key={e.id}>
          <b className="small row" style={{ gap: 6 }}>
            <span className="dot" style={{ background: e.color }} />
            {e.name}
          </b>
          <div className="track2">
            {projection.expenses
              .filter((x) => x.envelope_id === e.id && inRange(x.month))
              .map((x) => (
                <span key={`${x.planned_item_id}-${x.month}`} className="ms exp" style={{ left: `${at(x.month)}%`, top: 22 }} title={`${x.title} ${formatEuro(x.amount_cents)}`}>
                  <i />
                </span>
              ))}
            {projection.milestones
              .filter((m) => m.envelope_id === e.id && inRange(m.date))
              .map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className="ms"
                  style={{ left: `${at(m.date)}%` }}
                  onClick={() => onPick(m)}
                  title={`${m.title}: ${STATUS_LABEL[m.status]}`}
                >
                  <i style={{ background: STATUS_COLOR[m.status] }} />
                  {formatEuro(m.amount_cents)}
                </button>
              ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function AddMilestone({ projection, onDone }: { projection: Projection; onDone: () => void }) {
  const envelopes = projection.envelopes.filter((e) => e.kind !== "buffer");
  const [envelope, setEnvelope] = useState("");
  const [title, setTitle] = useState("");
  const [date, setDate] = useState("");
  const [amount, setAmount] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const cents = parseEuroToCents(amount);
    if (!envelope || !title.trim() || !date || !cents || cents <= 0) return setError("Fill in every field");
    const ok = await attempt(
      () => createMilestone({ envelope_id: Number(envelope), title: title.trim(), date, amount_cents: cents }),
      setError,
    );
    if (ok) {
      setTitle("");
      setAmount("");
      setDate("");
      onDone();
    }
  }

  return (
    <section className="panel">
      <h2>Add milestone</h2>
      <form className="form inline" onSubmit={(e) => void submit(e)}>
        <label className="field">
          Envelope
          <select id="ms-envelope" value={envelope} onChange={(e) => setEnvelope(e.target.value)}>
            <option value="">Choose…</option>
            {envelopes.map((e) => (
              <option key={e.id} value={e.id}>
                {e.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Title
          <input id="ms-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Deposit" />
        </label>
        <label className="field">
          Date
          <input id="ms-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className="field">
          Balance (€)
          <input id="ms-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <button type="submit" className="primary">Add</button>
      </form>
      {error && <p className="error">{error}</p>}
    </section>
  );
}

function AddPlanned({ projection, onDone }: { projection: Projection; onDone: () => void }) {
  const [direction, setDirection] = useState<Direction>("out");
  const [envelope, setEnvelope] = useState("");
  const [title, setTitle] = useState("");
  const [date, setDate] = useState("");
  const [amount, setAmount] = useState("");
  const [repeat, setRepeat] = useState<Repeat>("none");
  const [error, setError] = useState<string | null>(null);
  const headroom = date
    ? bufferHeadroom(projection, {
        dayIso: date,
        direction,
        envelopeId: envelope ? Number(envelope) : null,
        cents: parseEuroToCents(amount) ?? 0,
      })
    : null;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const cents = parseEuroToCents(amount);
    if (!title.trim() || !date || !cents || cents <= 0) return setError("Fill in title, date and amount");
    if (direction === "out" && !envelope) return setError("Choose the envelope that pays it");
    const ok = await attempt(
      () =>
        createPlanned({
          direction,
          envelope_id: envelope ? Number(envelope) : null,
          title: title.trim(),
          date,
          amount_cents: cents,
          repeat,
          end_date: null,
        }),
      setError,
    );
    if (ok) {
      setTitle("");
      setAmount("");
      setDate("");
      onDone();
    }
  }

  return (
    <section className="panel">
      <h2>Add expense or income</h2>
      <form className="form inline" onSubmit={(e) => void submit(e)}>
        <label className="field">
          Type
          <select id="pl-direction" value={direction} onChange={(e) => setDirection(e.target.value as Direction)}>
            <option value="out">Expense</option>
            <option value="in">Income</option>
          </select>
        </label>
        <label className="field">
          {direction === "out" ? "Paid from" : "Goes to"}
          <select id="pl-envelope" value={envelope} onChange={(e) => setEnvelope(e.target.value)}>
            <option value="">{direction === "out" ? "Choose…" : "The waterfall"}</option>
            {projection.envelopes.map((e) => (
              <option key={e.id} value={e.id}>
                {e.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Title
          <input id="pl-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Notary" />
        </label>
        <label className="field">
          Date
          <input id="pl-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className="field">
          Amount (€)
          <input id="pl-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        <label className="field">
          Repeats
          <select id="pl-repeat" value={repeat} onChange={(e) => setRepeat(e.target.value as Repeat)}>
            <option value="none">Once</option>
            <option value="monthly">Monthly</option>
            <option value="yearly">Yearly</option>
          </select>
        </label>
        <button type="submit" className="primary">Add</button>
      </form>
      <HeadroomNote headroom={headroom} />
      {headroom && repeat !== "none" && <p className="small mute">Headroom shown for the first time it happens.</p>}
      {error && <p className="error">{error}</p>}
    </section>
  );
}

function PlannedList({ projection, planned, onDone }: { projection: Projection; planned: PlannedItem[]; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const names = Object.fromEntries(projection.envelopes.map((e) => [e.id, e]));
  if (planned.length === 0) return null;
  return (
    <section className="panel scroll">
      <h2>Planned</h2>
      <table>
        <thead>
          <tr>
            <th>What</th>
            <th>Envelope</th>
            <th>Date</th>
            <th>Repeats</th>
            <th className="n">Amount</th>
            <th aria-label="Actions" />
          </tr>
        </thead>
        <tbody>
          {planned.map((p) => (
            <tr key={p.id}>
              <td>{p.title}</td>
              <td>
                {p.envelope_id ? (
                  <span className="row" style={{ gap: 6 }}>
                    <span className="dot" style={{ background: names[p.envelope_id]?.color }} />
                    {names[p.envelope_id]?.name}
                  </span>
                ) : (
                  <span className="mute">Waterfall</span>
                )}
              </td>
              <td>{dayLabel(p.date)}</td>
              <td>{REPEAT_LABEL[p.repeat]}</td>
              <td className="n" style={{ color: p.direction === "in" ? "var(--ok)" : undefined }}>
                {p.direction === "in" ? "+" : "−"}
                {formatEuro(p.amount_cents)}
              </td>
              <td>
                <button
                  type="button"
                  className="ghost icon"
                  aria-label={`Remove ${p.title}`}
                  onClick={async () => {
                    if (await attempt(() => deletePlanned(p.id), setError)) onDone();
                  }}
                >
                  ✕
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {error && <p className="error">{error}</p>}
    </section>
  );
}

function EditMilestone({ milestone, onClose, onDone }: { milestone: ProjectionMilestone; onClose: () => void; onDone: () => void }) {
  const [title, setTitle] = useState(milestone.title);
  const [date, setDate] = useState(milestone.date);
  const [amount, setAmount] = useState(centsToEuroInput(milestone.amount_cents));
  const [error, setError] = useState<string | null>(null);
  const status = STATUS_LABEL[milestone.status];

  async function save() {
    const cents = parseEuroToCents(amount);
    if (!title.trim() || !date || !cents || cents <= 0) return setError("Fill in every field");
    if (await attempt(() => updateMilestone(milestone.id, { title: title.trim(), date, amount_cents: cents }), setError)) onDone();
  }

  return (
    <Modal title={milestone.title} onClose={onClose}>
      <p>
        <b style={{ color: STATUS_COLOR[milestone.status] }}>{status}</b>
        {milestone.projected_cents !== null && ` · projected ${formatEuro(milestone.projected_cents)}`}
        {milestone.extra_per_month_cents > 0 && ` · +${formatEuro(milestone.extra_per_month_cents)}/month closes the gap`}
      </p>
      <div className="form inline">
        <label className="field">
          Title
          <input id="em-title" value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="field">
          Date
          <input id="em-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className="field">
          Balance (€)
          <input id="em-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="spread">
        <button
          type="button"
          onClick={async () => {
            if (await attempt(() => deleteMilestone(milestone.id), setError)) onDone();
          }}
        >
          Delete
        </button>
        <button type="button" className="primary" onClick={() => void save()}>
          Save
        </button>
      </div>
    </Modal>
  );
}
