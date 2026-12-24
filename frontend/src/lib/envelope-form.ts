import type { EnvelopeInput, MilestoneInput, PlannedInput, Repeat, RuleMode } from "@/lib/api";
import { parseEuroToCents } from "@/lib/money";
import { parsePercentToBp, suggestedMonthly } from "@/lib/plan";

export type Choice = "fixed_costs" | "savings_goal" | "one_time_purchase" | "one_time_income";

/** What the new-envelope dialog holds, as typed. */
export type EnvelopeForm = {
  name: string;
  type: Choice;
  mode: Exclude<RuleMode, "none">;
  amount: string;
  percent: string;
  target: string;
  date: string;
  /** Optional day to start saving; empty = from now. */
  startDate: string;
  saved: string;
  payMonthly: boolean;
  billAmount: string;
  billDate: string;
  billRepeat: Repeat;
  incomeTo: string;
};

export const EMPTY_FORM: EnvelopeForm = {
  name: "",
  type: "savings_goal",
  mode: "fixed",
  amount: "",
  percent: "",
  target: "",
  date: "",
  startDate: "",
  saved: "",
  payMonthly: true,
  billAmount: "",
  billDate: "",
  billRepeat: "yearly",
  incomeTo: "",
};

/** The rows to create: an envelope with its milestone and planned items, or only an income. */
export type EnvelopePlan =
  | { kind: "envelope"; envelope: EnvelopeInput; milestone?: Omit<MilestoneInput, "envelope_id">; planned?: Omit<PlannedInput, "envelope_id">[] }
  | { kind: "income"; planned: PlannedInput };

export type Built = { ok: true; plan: EnvelopePlan } | { ok: false; error: string };

const fail = (error: string): Built => ({ ok: false, error });

/** Whether the form asks what is already saved (not for loans or one-time income). */
export function asksSaved(form: Pick<EnvelopeForm, "type" | "payMonthly">): boolean {
  return form.type !== "one_time_income" && !(form.type === "fixed_costs" && form.payMonthly);
}

/** An optional euro field: empty is zero, anything else must be a valid amount of at least zero. */
function optionalCents(text: string): number | null {
  if (!text.trim()) return 0;
  const cents = parseEuroToCents(text);
  return cents === null || cents < 0 ? null : cents;
}

/** What taking the "already saved" amount out of Buffer leaves there; null when nothing is taken. */
export function bufferAfter(form: EnvelopeForm, bufferCents: number): number | null {
  if (!asksSaved(form)) return null;
  const saved = optionalCents(form.saved);
  return saved ? bufferCents - saved : null;
}

/** The suggested monthly amount for a purchase, once price and date are known. */
export function purchaseSuggestion(form: EnvelopeForm, firstMonth: string): number | null {
  const price = parseEuroToCents(form.target);
  if (form.type !== "one_time_purchase" || !price || price <= 0 || !form.date) return null;
  // Saving starts in the first open month, or later from the start date.
  const startMonth = form.startDate ? `${form.startDate.slice(0, 7)}-01` : "";
  const from = startMonth > firstMonth ? startMonth : firstMonth;
  return suggestedMonthly(price, optionalCents(form.saved) ?? 0, from, form.date);
}

/** Check the dialog and turn it into the rows to create. */
export function buildEnvelope(form: EnvelopeForm, firstMonth: string): Built {
  const name = form.name.trim();
  if (!name) return fail("Give it a name");

  if (form.type === "one_time_income") {
    const cents = parseEuroToCents(form.amount);
    if (!cents || cents <= 0 || !form.date) return fail("Enter an amount and a date");
    return {
      ok: true,
      plan: {
        kind: "income",
        planned: {
          title: name,
          direction: "in",
          amount_cents: cents,
          date: form.date,
          envelope_id: form.incomeTo ? Number(form.incomeTo) : null,
          repeat: "none",
          end_date: null,
        },
      },
    };
  }

  const saved = asksSaved(form) ? optionalCents(form.saved) : 0;
  if (saved === null) return fail("Enter what is already saved, or leave it empty");
  const envelope: EnvelopeInput = { name, kind: form.type, rule_mode: "fixed", rule_value: 0, from_buffer_cents: saved };
  if (form.startDate) {
    const endsOn = form.type === "fixed_costs" ? "" : form.date;
    if (endsOn && form.startDate > endsOn) return fail("Start saving before the goal date");
    envelope.start_date = form.startDate;
  }

  if (form.type === "fixed_costs") {
    const cents = parseEuroToCents(form.amount);
    if (!cents || cents <= 0) return fail("Enter the monthly amount");
    envelope.rule_value = cents;
    envelope.spend_monthly = form.payMonthly;
    const planned: Omit<PlannedInput, "envelope_id">[] = [];
    if (!form.payMonthly && (form.billAmount.trim() || form.billDate)) {
      const bill = parseEuroToCents(form.billAmount);
      if (!bill || bill <= 0 || !form.billDate) return fail("Enter the bill amount and date, or leave both empty");
      planned.push({ direction: "out", title: `${name} bill`, amount_cents: bill, date: form.billDate, repeat: form.billRepeat, end_date: null });
    }
    return { ok: true, plan: { kind: "envelope", envelope, planned } };
  }

  if (form.type === "one_time_purchase") {
    const price = parseEuroToCents(form.target);
    if (!price || price <= 0 || !form.date) return fail("Enter the price and the date");
    const typed = form.amount.trim() ? optionalCents(form.amount) : purchaseSuggestion(form, firstMonth);
    if (typed === null) return fail("The monthly amount is not valid");
    Object.assign(envelope, { rule_value: typed, target_cents: price, target_date: form.date });
    const title = `Buy ${name}`;
    return {
      ok: true,
      plan: {
        kind: "envelope",
        envelope,
        milestone: { title, date: form.date, amount_cents: price },
        planned: [{ direction: "out", title, amount_cents: price, date: form.date, repeat: "none", end_date: null }],
      },
    };
  }

  // Savings goal.
  envelope.rule_mode = form.mode;
  if (form.mode === "fixed") {
    const monthly = optionalCents(form.amount);
    if (monthly === null) return fail("Enter the monthly amount, or leave it empty to save nothing monthly");
    envelope.rule_value = monthly;
  } else if (form.mode === "percent") {
    const bp = parsePercentToBp(form.percent);
    if (!bp) return fail("Enter a percentage between 0.01 and 100");
    envelope.rule_value = bp;
  }
  let target: number | null = null;
  if (form.target.trim()) {
    target = parseEuroToCents(form.target);
    if (!target || target <= 0) return fail("The target is not a valid amount");
    envelope.target_cents = target;
  }
  if (form.date) envelope.target_date = form.date;
  const milestone = target && form.date ? { title: name, date: form.date, amount_cents: target } : undefined;
  return { ok: true, plan: { kind: "envelope", envelope, milestone } };
}
