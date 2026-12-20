// Pure helpers for the forecast item form and recurrence display labels.

import type {
  ForecastItem,
  ForecastItemCreateInput,
  ForecastItemUpdateInput,
  ForecastKind,
  RecurrenceFrequency,
  RecurrenceRule,
} from "@/lib/api";
import { centsToEuroInput, parseEuroToCents } from "@/lib/money";

const INT32_MAX = 2_147_483_647;

const MONTH_ABBREVIATIONS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

export type RecurrenceFormFrequency = "none" | RecurrenceFrequency;

export type ForecastFormState = {
  kind: ForecastKind;
  account_id: string;
  transfer_to_account_id: string;
  description: string;
  amount: string;
  amount_low: string;
  amount_high: string;
  slack_days: string;
  start_date: string;
  end_date: string;
  recurrence_frequency: RecurrenceFormFrequency;
  recurrence_interval: string;
  day_of_month: string;
  is_confirmed: boolean;
};

export type BuildForecastResult =
  | { ok: true; payload: ForecastItemCreateInput }
  | { ok: false; error: string };

function fail(error: string): { ok: false; error: string } {
  return { ok: false, error };
}

function parseIsoDate(value: string): { year: number; month: number; day: number } | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  const date = new Date(Date.UTC(year, month - 1, day));
  if (
    date.getUTCFullYear() !== year ||
    date.getUTCMonth() !== month - 1 ||
    date.getUTCDate() !== day
  ) {
    return null;
  }
  return { year, month, day };
}

function parsePositiveId(value: string): number | null {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const parsed = Number(trimmed);
  if (!Number.isSafeInteger(parsed) || parsed < 1) return null;
  return parsed;
}

function daysInMonth(year: number, month: number): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function clampSuffix(day: number): string {
  return day >= 29 ? " (or last day)" : "";
}

/**
 * Human-readable recurrence label. For yearly rules the month is taken from
 * the item's start date when available, since the rule only stores the day.
 */
export function formatRecurrence(rule: RecurrenceRule | null, startDate?: string): string {
  if (rule === null) return "One-off";

  const interval = rule.interval ?? 1;
  const day = rule.day_of_month ?? null;

  switch (rule.frequency) {
    case "weekly":
      return interval === 1 ? "Every week" : `Every ${interval} weeks`;
    case "monthly": {
      const base = interval === 1 ? "Every month" : `Every ${interval} months`;
      if (day === null) return base;
      return `${base} on day ${day}${clampSuffix(day)}`;
    }
    case "yearly": {
      const base = interval === 1 ? "Every year" : `Every ${interval} years`;
      const start = startDate ? parseIsoDate(startDate) : null;
      if (day === null && start === null) return base;
      const resolvedDay = day ?? start?.day ?? null;
      if (resolvedDay === null) return base;
      if (start !== null) {
        const month = start.month;
        const suffix =
          resolvedDay > daysInMonth(start.year, month) ? " (or last day)" : "";
        return `${base} on ${resolvedDay} ${MONTH_ABBREVIATIONS[month - 1]}${suffix}`;
      }
      return `${base} on day ${resolvedDay}${clampSuffix(resolvedDay)}`;
    }
  }
}

export function emptyForecastForm(today: string): ForecastFormState {
  return {
    kind: "expense",
    account_id: "",
    transfer_to_account_id: "",
    description: "",
    amount: "",
    amount_low: "",
    amount_high: "",
    slack_days: "",
    start_date: today,
    end_date: "",
    recurrence_frequency: "none",
    recurrence_interval: "1",
    day_of_month: "",
    is_confirmed: false,
  };
}

export function forecastToFormState(item: ForecastItem): ForecastFormState {
  return {
    kind: item.kind,
    account_id: String(item.account_id),
    transfer_to_account_id:
      item.transfer_to_account_id !== null ? String(item.transfer_to_account_id) : "",
    description: item.description,
    amount: centsToEuroInput(item.amount_cents),
    amount_low:
      item.amount_low_cents !== null ? centsToEuroInput(item.amount_low_cents) : "",
    amount_high:
      item.amount_high_cents !== null ? centsToEuroInput(item.amount_high_cents) : "",
    slack_days: String(item.slack_days),
    start_date: item.start_date,
    end_date: item.end_date ?? "",
    recurrence_frequency: item.recurrence_rule?.frequency ?? "none",
    recurrence_interval: String(item.recurrence_rule?.interval ?? 1),
    day_of_month:
      item.recurrence_rule?.day_of_month != null
        ? String(item.recurrence_rule.day_of_month)
        : "",
    is_confirmed: item.is_confirmed,
  };
}

export function buildForecastPayload(form: ForecastFormState): BuildForecastResult {
  const kind = form.kind;
  if (kind !== "income" && kind !== "expense" && kind !== "transfer") {
    return fail("Choose a forecast kind.");
  }

  const accountId = parsePositiveId(form.account_id);
  if (accountId === null) {
    return fail("Choose an account.");
  }

  let transferToAccountId: number | null = null;
  if (kind === "transfer") {
    transferToAccountId = parsePositiveId(form.transfer_to_account_id);
    if (transferToAccountId === null) {
      return fail("Choose a transfer target account.");
    }
    if (transferToAccountId === accountId) {
      return fail("The transfer target must differ from the source account.");
    }
  }

  const description = form.description.trim();
  if (!description) {
    return fail("Enter a description.");
  }

  const amountCents = parseEuroToCents(form.amount);
  if (amountCents === null || amountCents <= 0) {
    return fail("Enter a valid positive amount in euro.");
  }

  let amountLowCents: number | null = null;
  if (form.amount_low.trim() !== "") {
    amountLowCents = parseEuroToCents(form.amount_low);
    if (amountLowCents === null || amountLowCents <= 0) {
      return fail("Enter a valid positive low amount in euro.");
    }
  }

  let amountHighCents: number | null = null;
  if (form.amount_high.trim() !== "") {
    amountHighCents = parseEuroToCents(form.amount_high);
    if (amountHighCents === null || amountHighCents <= 0) {
      return fail("Enter a valid positive high amount in euro.");
    }
  }

  if (amountLowCents !== null && amountHighCents !== null && amountLowCents > amountHighCents) {
    return fail("Low amount must not exceed the high amount.");
  }
  if (amountLowCents !== null && amountLowCents > amountCents) {
    return fail("Low amount must not exceed the amount.");
  }
  if (amountHighCents !== null && amountCents > amountHighCents) {
    return fail("High amount must not be less than the amount.");
  }

  let slackDays = 0;
  const slackText = form.slack_days.trim();
  if (slackText !== "") {
    if (!/^\d+$/.test(slackText)) {
      return fail("Enter slack days as a whole number of 0 or more.");
    }
    slackDays = Number(slackText);
    if (!Number.isSafeInteger(slackDays) || slackDays < 0 || slackDays > INT32_MAX) {
      return fail("Enter slack days as a whole number of 0 or more.");
    }
  }

  const startDate = form.start_date.trim();
  if (parseIsoDate(startDate) === null) {
    return fail("Choose a valid start date.");
  }

  let endDate: string | null = null;
  const endText = form.end_date.trim();
  if (endText !== "") {
    if (parseIsoDate(endText) === null) {
      return fail("Choose a valid end date.");
    }
    if (endText < startDate) {
      return fail("End date must not be before the start date.");
    }
    endDate = endText;
  }

  let recurrenceRule: RecurrenceRule | null = null;
  if (form.recurrence_frequency !== "none") {
    const frequency = form.recurrence_frequency;
    if (frequency !== "weekly" && frequency !== "monthly" && frequency !== "yearly") {
      return fail("Choose a recurrence frequency.");
    }

    let interval = 1;
    const intervalText = form.recurrence_interval.trim();
    if (intervalText !== "") {
      if (!/^\d+$/.test(intervalText)) {
        return fail("Enter a recurrence interval of 1 or more.");
      }
      interval = Number(intervalText);
      if (!Number.isSafeInteger(interval) || interval < 1) {
        return fail("Enter a recurrence interval of 1 or more.");
      }
    }

    let dayOfMonth: number | null = null;
    const dayText = form.day_of_month.trim();
    if (frequency !== "weekly" && dayText !== "") {
      if (!/^\d+$/.test(dayText)) {
        return fail("Day of month must be a whole number between 1 and 31.");
      }
      dayOfMonth = Number(dayText);
      if (dayOfMonth < 1 || dayOfMonth > 31) {
        return fail("Day of month must be a whole number between 1 and 31.");
      }
    }

    recurrenceRule = {
      frequency,
      interval,
      day_of_month: dayOfMonth,
    };
  }

  const payload: ForecastItemCreateInput = {
    account_id: accountId,
    kind,
    description,
    amount_cents: amountCents,
    amount_low_cents: amountLowCents,
    amount_high_cents: amountHighCents,
    slack_days: slackDays,
    start_date: startDate,
    end_date: endDate,
    recurrence_rule: recurrenceRule,
    is_confirmed: form.is_confirmed,
  };
  if (kind === "transfer") {
    payload.transfer_to_account_id = transferToAccountId;
  }

  return { ok: true, payload };
}

/**
 * Turn a validated create payload into a PATCH payload. Every nullable field
 * is explicit so clearing values (including switching away from transfer)
 * actually clears them on the backend instead of leaving stale data behind.
 */
export function toForecastUpdateInput(payload: ForecastItemCreateInput): ForecastItemUpdateInput {
  return {
    ...payload,
    transfer_to_account_id:
      payload.kind === "transfer" ? (payload.transfer_to_account_id ?? null) : null,
  };
}
