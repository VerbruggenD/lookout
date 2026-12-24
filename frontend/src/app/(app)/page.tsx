"use client";

import Link from "next/link";
import { RequireAuth } from "@/components/require-auth";
import { Loading } from "@/components/bits";
import { MonthBar, StackChart } from "@/components/charts";
import { fetchProjection, type Projection, type ProjectionMilestone } from "@/lib/api";
import { addMonths, dayLabel, formatEuro, monthLong, periodLabel, STATUS_LABEL, withNow } from "@/lib/plan";
import { useLoad } from "@/lib/use-load";

const load = () => fetchProjection(12);

export default function DashboardPage() {
  return (
    <RequireAuth>
      <Dashboard />
    </RequireAuth>
  );
}

const STATUS_COLOR: Record<string, string> = {
  reached: "var(--ok)",
  close: "var(--warn)",
  short: "var(--short)",
  outside: "var(--grey)",
  past: "var(--grey)",
};

function Dashboard() {
  const { data, error } = useLoad(load);
  if (!data) return <Loading error={error} />;
  if (data.monthly_savings_cents === 0 || data.envelopes.length <= 1) return <Welcome data={data} />;

  const plan = data.months.filter((m) => !m.actual);
  const next = plan[0];
  const total = data.envelopes.reduce((sum, e) => sum + e.balance_cents, 0);
  const upcoming = data.milestones.filter((m) => m.status !== "past").slice(0, 4);
  const names = Object.fromEntries(data.envelopes.map((e) => [e.id, e]));
  const needsClose = data.first_month < data.current_month;
  const warnings = plan.flatMap((m) =>
    m.items
      .filter((i) => i.balance_cents < 0 || i.shortfall_cents > 0)
      .map((i) => ({ month: m.month, item: i })),
  );
  const firstWarning = new Map<number, (typeof warnings)[number]>();
  for (const w of warnings) if (!firstWarning.has(w.item.envelope_id)) firstWarning.set(w.item.envelope_id, w);

  return (
    <>
      <div className="grid2" style={{ alignItems: "end" }}>
        <h1>
          Saving {formatEuro(data.monthly_savings_cents)} a month into {data.envelopes.length} envelopes
        </h1>
        <div className="figs">
          <div>
            <b>{formatEuro(next?.free_cents ?? 0)}</b>
            <span>free savings / month</span>
          </div>
          <div>
            <b>{formatEuro(total)}</b>
            <span>in envelopes now</span>
          </div>
          <div>
            <b>{formatEuro(plan.at(-1)?.total_cents ?? 0)}</b>
            <span>planned at the start of {monthLong(addMonths(plan.at(-1)?.month ?? data.first_month, 1))}</span>
          </div>
        </div>
      </div>

      {needsClose && (
        <div className="panel spread" style={{ borderLeft: "6px solid var(--hot)" }}>
          <span>
            <b>{periodLabel(data.first_month, data.month_start_day)}</b> is over: enter your bank balances to keep the
            plan true.
          </span>
          <Link href="/close" className="btn primary">
            Close {monthLong(data.first_month)}
          </Link>
        </div>
      )}

      <section className="panel" aria-label="Envelope projection">
        <StackChart
          months={withNow(data.months, data.envelopes, data.first_month)}
          envelopes={[...data.envelopes, ...data.past_envelopes]}
        />
        {next && (
          <div style={{ marginTop: 8 }}>
            <p className="small">
              <b>{periodLabel(next.month, data.month_start_day)}</b>{" "}
              <span className="mute">
                · where this month&apos;s income goes, to spend from {monthLong(addMonths(next.month, 1))}
              </span>
            </p>
            <MonthBar month={next} envelopes={data.envelopes} />
          </div>
        )}
      </section>

      <div className="grid2">
        <section className="panel">
          <div className="spread">
            <h2>Next milestones</h2>
            <Link href="/agenda" className="small">
              Agenda →
            </Link>
          </div>
          {upcoming.length === 0 ? (
            <p className="mute">No milestones yet. Add one in the agenda.</p>
          ) : (
            upcoming.map((m) => <MilestoneRow key={m.id} m={m} color={names[m.envelope_id]?.color} />)
          )}
        </section>
        <section className="panel">
          <h2>Needs attention</h2>
          {firstWarning.size === 0 ? (
            <p className="ok">Every envelope gets what it asks for and stays above zero.</p>
          ) : (
            [...firstWarning.values()].map(({ month, item }) => (
              <p key={item.envelope_id} className="row">
                <span className="dot" style={{ background: names[item.envelope_id]?.color }} />
                <span>
                  <b>{names[item.envelope_id]?.name}</b>{" "}
                  {item.balance_cents < 0
                    ? `drops to ${formatEuro(item.balance_cents)} in ${monthLong(month)}`
                    : `gets ${formatEuro(item.shortfall_cents)} less than asked in ${monthLong(month)}`}
                </span>
              </p>
            ))
          )}
        </section>
      </div>
    </>
  );
}

function MilestoneRow({ m, color }: { m: ProjectionMilestone; color?: string }) {
  return (
    <div className="env" style={{ gridTemplateColumns: "6px minmax(0,1fr) auto" }}>
      <span className="bar" style={{ background: color }} />
      <div>
        <div className="name">{m.title}</div>
        <div className="small mute">
          {dayLabel(m.date)} · {formatEuro(m.amount_cents)}
          {m.status === "short" || m.status === "close"
            ? ` · +${formatEuro(m.extra_per_month_cents)}/month closes the gap`
            : ""}
        </div>
      </div>
      <span className="chip" style={{ borderColor: STATUS_COLOR[m.status], color: STATUS_COLOR[m.status] }}>
        {STATUS_LABEL[m.status]}
      </span>
    </div>
  );
}

function Welcome({ data }: { data: Projection }) {
  const steps = [
    { done: data.monthly_savings_cents > 0, text: "Add your incomes and save %", href: "/settings" },
    { done: data.envelopes.length > 1, text: "Create your first envelopes", href: "/envelopes" },
    { done: false, text: "Close your first month with your bank balances", href: "/close" },
  ];
  return (
    <section className="panel empty">
      <h1>Three steps to your plan</h1>
      <ol className="form" style={{ textAlign: "left", paddingLeft: 20 }}>
        {steps.map((s) => (
          <li key={s.text}>
            {s.done ? <s className="mute">{s.text}</s> : <Link href={s.href}>{s.text}</Link>}
          </li>
        ))}
      </ol>
    </section>
  );
}
