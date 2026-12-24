import type { Direction, Projection } from "@/lib/api";
import { periodOf } from "@/lib/plan";

type Plan = Pick<Projection, "months" | "envelopes" | "month_start_day">;

/** What a planned one-time item would do to Buffer (and to the envelope paying it). */
export type Headroom =
  | { status: "past"; month: string }
  | { status: "beyond"; month: string; lastMonth: string }
  | {
      status: "ok";
      month: string;
      /** Buffer at the end of that budget month, as planned now. */
      bufferCents: number;
      /** The lowest Buffer gets from that month on: a one-time amount moves every later month. */
      lowestCents: number;
      lowestMonth: string;
      /** The lowest Buffer gets with the item; null when the waterfall splits it (income to the waterfall). */
      afterCents: number | null;
      /** For an expense from another envelope: what that envelope keeps at its lowest. */
      payer: { name: string; lowestCents: number; afterCents: number } | null;
      /** What Buffer must cover because the paying envelope runs short. */
      coverCents: number;
    };

function balances(plan: Plan, envelopeId: number, from: string) {
  return plan.months
    .filter((m) => !m.actual && m.month >= from)
    .map((m) => ({ month: m.month, cents: m.items.find((i) => i.envelope_id === envelopeId)?.balance_cents ?? 0 }));
}

function lowest(rows: { month: string; cents: number }[]) {
  return rows.reduce((low, row) => (row.cents < low.cents ? row : low), rows[0]);
}

/**
 * Buffer headroom for a one-time expense or income on `dayIso`.
 * `envelopeId` is the envelope paying (expense) or receiving (income); null = the waterfall.
 */
export function bufferHeadroom(
  plan: Plan,
  item: { dayIso: string; direction: Direction; envelopeId: number | null; cents: number },
): Headroom | null {
  const buffer = plan.envelopes.find((e) => e.kind === "buffer");
  const planned = plan.months.filter((m) => !m.actual);
  if (!buffer || planned.length === 0 || !item.dayIso) return null;
  const month = periodOf(item.dayIso, plan.month_start_day);
  if (month < planned[0].month) return { status: "past", month };
  const lastMonth = planned[planned.length - 1].month;
  if (month > lastMonth) return { status: "beyond", month, lastMonth };

  const bufferRows = balances(plan, buffer.id, month);
  const low = lowest(bufferRows);
  const base = { status: "ok" as const, month, bufferCents: bufferRows[0].cents, lowestCents: low.cents, lowestMonth: low.month };
  const cents = Math.max(0, item.cents);

  if (item.direction === "in") {
    if (item.envelopeId === null) return { ...base, afterCents: null, payer: null, coverCents: 0 };
    const afterCents = item.envelopeId === buffer.id ? low.cents + cents : low.cents;
    return { ...base, afterCents, payer: null, coverCents: 0 };
  }

  if (item.envelopeId === null || item.envelopeId === buffer.id) {
    return { ...base, afterCents: low.cents - cents, payer: null, coverCents: 0 };
  }
  const envelope = plan.envelopes.find((e) => e.id === item.envelopeId);
  const payerLow = lowest(balances(plan, item.envelopeId, month));
  const payerAfter = payerLow.cents - cents;
  // What the envelope cannot pay itself has to come from Buffer at the next close.
  const coverCents = Math.max(0, -payerAfter) - Math.max(0, -payerLow.cents);
  return {
    ...base,
    afterCents: low.cents - coverCents,
    payer: { name: envelope?.name ?? "", lowestCents: payerLow.cents, afterCents: payerAfter },
    coverCents,
  };
}

/**
 * Money that flows each month to Buffer and "the rest" envelopes: what is left
 * after locked, fixed and percentage envelopes. The lowest month between
 * `fromMonth` and `toMonth` (inclusive), or null without planned months there.
 */
export function monthlyRoom(plan: Plan, fromMonth: string, toMonth: string): { month: string; cents: number } | null {
  const flexibleRest = new Set(plan.envelopes.filter((e) => e.kind === "buffer" || e.rule_mode === "remainder").map((e) => e.id));
  const rows = plan.months
    .filter((m) => !m.actual && m.month >= fromMonth && m.month <= toMonth)
    .map((m) => ({
      month: m.month,
      cents: m.items.filter((i) => flexibleRest.has(i.envelope_id)).reduce((sum, i) => sum + i.allocated_cents, 0),
    }));
  return rows.length ? lowest(rows) : null;
}
