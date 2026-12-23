// Pure helpers for the planner screens: formatting, rule labels, the rebalance
// math behind the sliders, and stacking for the envelope chart.
import type { Envelope, EnvelopeKind, MilestoneStatus, ProjectionMonth } from "@/lib/api";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

/** Whole euros with a real minus sign, e.g. -42000 -> "−€420". */
export function formatEuro(cents: number): string {
  const euros = Math.round(Math.abs(cents) / 100);
  const grouped = String(euros).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${cents < 0 && euros !== 0 ? "−" : ""}€${grouped}`;
}

/** Signed whole euros, e.g. 1500 -> "+€15". */
export function formatSigned(cents: number): string {
  return cents > 0 ? `+${formatEuro(cents)}` : formatEuro(cents);
}

/** Basis points as a percentage, e.g. 8000 -> "80%", 1250 -> "12.5%". */
export function formatBp(bp: number): string {
  return `${Number((bp / 100).toFixed(2))}%`;
}

/** Parse "12,5" or "12.5" (percent) into basis points, or null when invalid. */
export function parsePercentToBp(input: string): number | null {
  const text = input.replace(/[\s%]/g, "").replace(",", ".");
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(text)) return null;
  const bp = Math.round(Number(text) * 100);
  return bp >= 0 && bp <= 10000 ? bp : null;
}

/** Parse an ISO date without the UTC shift of `new Date("2027-01-01")`. */
function parts(iso: string): [number, number, number] {
  const [y, m, d] = iso.split("-").map(Number);
  return [y, m, d || 1];
}

export function monthShort(iso: string): string {
  return MONTHS[parts(iso)[1] - 1];
}

export function monthLong(iso: string): string {
  const [y, m] = parts(iso);
  return `${MONTHS_LONG[m - 1]} ${y}`;
}

/** "December 2026", or "December 2026 · 10 Dec – 9 Jan" when months start later than the 1st. */
export function periodLabel(monthIsoValue: string, startDay: number): string {
  if (startDay <= 1) return monthLong(monthIsoValue);
  const [y, m] = parts(monthIsoValue);
  const next = m === 12 ? 1 : m + 1;
  return `${MONTHS_LONG[m - 1]} ${y} · ${startDay} ${MONTHS[m - 1]} – ${startDay - 1} ${MONTHS[next - 1]}`;
}

/** The day a budget month can be closed: "10 January" (or "1 January"). */
export function closeDayLabel(monthIsoValue: string, startDay: number): string {
  const [, m] = parts(monthIsoValue);
  return `${startDay} ${MONTHS_LONG[m % 12]}`;
}

export function dayLabel(iso: string): string {
  const [y, m, d] = parts(iso);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

export function monthIso(year: number, month: number): string {
  return `${year}-${String(month).padStart(2, "0")}-01`;
}

/** First day of the local month of `today` as ISO. */
export function thisMonth(today: Date = new Date()): string {
  return monthIso(today.getFullYear(), today.getMonth() + 1);
}

export function todayIso(today: Date = new Date()): string {
  return `${thisMonth(today).slice(0, 8)}${String(today.getDate()).padStart(2, "0")}`;
}

export function addMonths(iso: string, count: number): string {
  const [y, m] = parts(iso);
  const index = y * 12 + (m - 1) + count;
  return monthIso(Math.floor(index / 12), (index % 12) + 1);
}

export function monthsBetween(firstIso: string, lastIso: string): number {
  const [y1, m1] = parts(firstIso);
  const [y2, m2] = parts(lastIso);
  return Math.max(0, (y2 - y1) * 12 + (m2 - m1) + 1);
}

/** Monthly amount that reaches the target by the due month (same rule as the server). */
export function suggestedMonthly(targetCents: number, balanceCents: number, firstIso: string, dueIso: string): number {
  const months = monthsBetween(firstIso, dueIso);
  const gap = Math.max(0, targetCents - balanceCents);
  return months === 0 ? gap : Math.ceil(gap / months);
}

export const KIND_LABEL: Record<EnvelopeKind, string> = {
  fixed_costs: "Fixed costs",
  savings_goal: "Savings goal",
  one_time_purchase: "One-time purchase",
  buffer: "Buffer",
};

export function ruleLabel(
  envelope: Pick<Envelope, "rule_mode" | "rule_value" | "target_cents"> & { spend_monthly?: boolean },
): string {
  const cap = envelope.target_cents ? ` · up to ${formatEuro(envelope.target_cents)}` : "";
  if (envelope.spend_monthly) return `${formatEuro(envelope.rule_value)} paid every month`;
  switch (envelope.rule_mode) {
    case "fixed":
      return `${formatEuro(envelope.rule_value)} / month${cap}`;
    case "percent":
      return `${formatBp(envelope.rule_value)} of free savings${cap}`;
    case "remainder":
      return `Equal share of the rest${cap}`;
    default:
      return "Takes what is left over";
  }
}

export const STATUS_LABEL: Record<MilestoneStatus, string> = {
  reached: "Reached",
  close: "Within 10%",
  short: "Short",
  outside: "Beyond the plan",
  past: "Past",
};

// Rebalance ------------------------------------------------------------------

export type Changes = Record<number, number>;

export function sumChanges(changes: Changes): number {
  return Object.values(changes).reduce((total, value) => total + value, 0);
}

/** What is still left to assign; 0 means the sliders balance the difference. */
export function leftToAssign(differenceCents: number, changes: Changes): number {
  return differenceCents - sumChanges(changes);
}

/**
 * Preset: a shortfall is taken from the lowest-priority envelopes first
 * (never below zero); a surplus goes to the lowest-priority envelope.
 * `envelopes` must be the flexible envelopes, highest priority first.
 */
export function fromLowestPriority(
  differenceCents: number,
  envelopes: Pick<Envelope, "id" | "balance_cents">[],
): Changes {
  const changes: Changes = Object.fromEntries(envelopes.map((e) => [e.id, 0]));
  if (envelopes.length === 0 || differenceCents === 0) return changes;
  const reversed = [...envelopes].reverse();
  if (differenceCents > 0) {
    changes[reversed[0].id] = differenceCents;
    return changes;
  }
  let need = -differenceCents;
  for (const envelope of reversed) {
    const take = Math.min(need, Math.max(0, envelope.balance_cents));
    changes[envelope.id] = take ? -take : 0;
    need -= take;
  }
  if (need > 0) changes[reversed[0].id] -= need;
  return changes;
}

/** Preset: split the difference evenly; leftover cents go to the first envelopes. */
export function spreadEvenly(differenceCents: number, ids: number[]): Changes {
  if (ids.length === 0) return {};
  const sign = differenceCents < 0 ? -1 : 1;
  const total = Math.abs(differenceCents);
  const base = Math.floor(total / ids.length);
  const extra = total % ids.length;
  return Object.fromEntries(ids.map((id, i) => [id, sign * (base + (i < extra ? 1 : 0))]));
}

// Chart ----------------------------------------------------------------------

export type Band = { envelopeId: number; lower: number[]; upper: number[]; last: number };

/** Stack envelope balances (negative balances count as 0) in the given order. */
export function stackBands(months: ProjectionMonth[], order: number[]): Band[] {
  const base = months.map(() => 0);
  return order.map((envelopeId) => {
    const values = months.map(
      (m) => Math.max(0, m.items.find((i) => i.envelope_id === envelopeId)?.balance_cents ?? 0),
    );
    const lower = [...base];
    const upper = values.map((v, i) => (base[i] += v));
    const lastItem = months.at(-1)?.items.find((i) => i.envelope_id === envelopeId);
    return { envelopeId, lower, upper, last: lastItem?.balance_cents ?? 0 };
  });
}

/** A round axis maximum above `value`, in cents. */
export function niceMax(value: number): number {
  if (value <= 0) return 100_000;
  const step = 10 ** Math.floor(Math.log10(value));
  for (const f of [1, 2, 2.5, 5, 10]) if (f * step >= value) return f * step;
  return 10 * step;
}

/** Spread label positions so neighbours are at least `gap` apart (y grows downwards). */
export function spreadLabels(ys: number[], gap: number): number[] {
  const order = ys.map((y, i) => ({ y, i })).sort((a, b) => b.y - a.y);
  for (let k = 1; k < order.length; k++) {
    if (order[k - 1].y - order[k].y < gap) order[k].y = order[k - 1].y - gap;
  }
  const out = [...ys];
  for (const { y, i } of order) out[i] = y;
  return out;
}
