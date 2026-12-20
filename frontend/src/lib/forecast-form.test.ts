import { describe, expect, it } from "vitest";
import type { ForecastItem } from "@/lib/api";
import {
  buildForecastPayload,
  emptyForecastForm,
  forecastToFormState,
  formatRecurrence,
  toForecastUpdateInput,
  type ForecastFormState,
} from "@/lib/forecast-form";

function form(overrides: Partial<ForecastFormState> = {}): ForecastFormState {
  return {
    kind: "income",
    account_id: "1",
    transfer_to_account_id: "",
    description: "Salary",
    amount: "2500.00",
    amount_low: "",
    amount_high: "",
    slack_days: "",
    start_date: "2026-01-01",
    end_date: "",
    recurrence_frequency: "none",
    recurrence_interval: "1",
    day_of_month: "",
    is_confirmed: false,
    ...overrides,
  };
}

function item(overrides: Partial<ForecastItem> = {}): ForecastItem {
  return {
    id: 7,
    account_id: 1,
    transfer_to_account_id: null,
    kind: "income",
    description: "Salary",
    amount_cents: 250000,
    amount_low_cents: null,
    amount_high_cents: null,
    slack_days: 0,
    start_date: "2026-01-01",
    end_date: null,
    recurrence_rule: null,
    is_confirmed: false,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("formatRecurrence", () => {
  it("labels one-off and weekly rules", () => {
    expect(formatRecurrence(null)).toBe("One-off");
    expect(formatRecurrence({ frequency: "weekly" })).toBe("Every week");
    expect(formatRecurrence({ frequency: "weekly", interval: 1 })).toBe("Every week");
    expect(formatRecurrence({ frequency: "weekly", interval: 2 })).toBe("Every 2 weeks");
  });

  it("labels monthly rules with and without a day of month", () => {
    expect(formatRecurrence({ frequency: "monthly" })).toBe("Every month");
    expect(formatRecurrence({ frequency: "monthly", interval: 1, day_of_month: 15 })).toBe(
      "Every month on day 15",
    );
    expect(formatRecurrence({ frequency: "monthly", interval: 1, day_of_month: 31 })).toBe(
      "Every month on day 31 (or last day)",
    );
    expect(formatRecurrence({ frequency: "monthly", interval: 3, day_of_month: 15 })).toBe(
      "Every 3 months on day 15",
    );
  });

  it("labels yearly rules using the start date month when available", () => {
    expect(formatRecurrence({ frequency: "yearly" }, "2026-03-12")).toBe(
      "Every year on 12 Mar",
    );
    expect(
      formatRecurrence({ frequency: "yearly", interval: 2, day_of_month: 15 }, "2026-03-12"),
    ).toBe("Every 2 years on 15 Mar");
    expect(formatRecurrence({ frequency: "yearly", day_of_month: 5 })).toBe(
      "Every year on day 5",
    );
    expect(formatRecurrence({ frequency: "yearly" })).toBe("Every year");
  });
});

describe("emptyForecastForm", () => {
  it("starts as a one-off expense on the supplied date", () => {
    expect(emptyForecastForm("2026-02-01")).toEqual({
      kind: "expense",
      account_id: "",
      transfer_to_account_id: "",
      description: "",
      amount: "",
      amount_low: "",
      amount_high: "",
      slack_days: "",
      start_date: "2026-02-01",
      end_date: "",
      recurrence_frequency: "none",
      recurrence_interval: "1",
      day_of_month: "",
      is_confirmed: false,
    });
  });
});

describe("buildForecastPayload", () => {
  it("builds a minimal one-off payload and trims text fields", () => {
    const result = buildForecastPayload(form({ description: "  Salary  ", amount: "2,500.00" }));
    expect(result).toEqual({
      ok: true,
      payload: {
        account_id: 1,
        kind: "income",
        description: "Salary",
        amount_cents: 250000,
        amount_low_cents: null,
        amount_high_cents: null,
        slack_days: 0,
        start_date: "2026-01-01",
        end_date: null,
        recurrence_rule: null,
        is_confirmed: false,
      },
    });
    if (result.ok) {
      expect(result.payload).not.toHaveProperty("transfer_to_account_id");
    }
  });

  it("builds a full transfer payload with range, slack, end date and recurrence", () => {
    const result = buildForecastPayload(
      form({
        kind: "transfer",
        account_id: "2",
        transfer_to_account_id: "5",
        description: "To savings",
        amount: "1.234,56",
        amount_low: "1200",
        amount_high: "1300",
        slack_days: "3",
        start_date: "2026-03-01",
        end_date: "2026-12-31",
        recurrence_frequency: "monthly",
        recurrence_interval: "2",
        day_of_month: "15",
        is_confirmed: true,
      }),
    );
    expect(result).toEqual({
      ok: true,
      payload: {
        account_id: 2,
        transfer_to_account_id: 5,
        kind: "transfer",
        description: "To savings",
        amount_cents: 123456,
        amount_low_cents: 120000,
        amount_high_cents: 130000,
        slack_days: 3,
        start_date: "2026-03-01",
        end_date: "2026-12-31",
        recurrence_rule: { frequency: "monthly", interval: 2, day_of_month: 15 },
        is_confirmed: true,
      },
    });
  });

  it("defaults interval to 1 and omits day_of_month for weekly recurrence", () => {
    const result = buildForecastPayload(
      form({
        recurrence_frequency: "weekly",
        recurrence_interval: "",
        day_of_month: "15",
      }),
    );
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.payload.recurrence_rule).toEqual({
        frequency: "weekly",
        interval: 1,
        day_of_month: null,
      });
    }
  });

  it("rejects missing or inconsistent required fields with clear messages", () => {
    const cases: Array<[Partial<ForecastFormState>, string]> = [
      [{ account_id: "" }, "Choose an account."],
      [{ account_id: "abc" }, "Choose an account."],
      [{ kind: "transfer", transfer_to_account_id: "" }, "Choose a transfer target account."],
      [
        { kind: "transfer", account_id: "1", transfer_to_account_id: "1" },
        "The transfer target must differ from the source account.",
      ],
      [{ description: "   " }, "Enter a description."],
      [{ amount: "" }, "Enter a valid positive amount in euro."],
      [{ amount: "0" }, "Enter a valid positive amount in euro."],
      [{ amount: "-10" }, "Enter a valid positive amount in euro."],
      [{ amount: "12.345" }, "Enter a valid positive amount in euro."],
      [{ amount_low: "0" }, "Enter a valid positive low amount in euro."],
      [{ amount_high: "abc" }, "Enter a valid positive high amount in euro."],
      [{ amount: "100", amount_low: "101" }, "Low amount must not exceed the amount."],
      [{ amount: "100", amount_high: "99" }, "High amount must not be less than the amount."],
      [
        { amount: "100", amount_low: "110", amount_high: "105" },
        "Low amount must not exceed the high amount.",
      ],
      [{ slack_days: "-1" }, "Enter slack days as a whole number of 0 or more."],
      [{ slack_days: "1.5" }, "Enter slack days as a whole number of 0 or more."],
      [{ slack_days: "many" }, "Enter slack days as a whole number of 0 or more."],
      [{ start_date: "" }, "Choose a valid start date."],
      [{ start_date: "2026-02-30" }, "Choose a valid start date."],
      [{ end_date: "2025-12-31" }, "End date must not be before the start date."],
      [{ end_date: "not-a-date" }, "Choose a valid end date."],
      [
        { recurrence_frequency: "monthly", recurrence_interval: "0" },
        "Enter a recurrence interval of 1 or more.",
      ],
      [
        { recurrence_frequency: "monthly", recurrence_interval: "two" },
        "Enter a recurrence interval of 1 or more.",
      ],
      [
        { recurrence_frequency: "monthly", day_of_month: "0" },
        "Day of month must be a whole number between 1 and 31.",
      ],
      [
        { recurrence_frequency: "yearly", day_of_month: "32" },
        "Day of month must be a whole number between 1 and 31.",
      ],
      [
        { recurrence_frequency: "monthly", day_of_month: "15.5" },
        "Day of month must be a whole number between 1 and 31.",
      ],
    ];

    for (const [overrides, message] of cases) {
      const result = buildForecastPayload(form(overrides));
      expect(result).toEqual({ ok: false, error: message });
    }
  });

  it("accepts an end date equal to the start date", () => {
    const result = buildForecastPayload(
      form({ start_date: "2026-03-10", end_date: "2026-03-10" }),
    );
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.payload.end_date).toBe("2026-03-10");
  });
});

describe("forecastToFormState and round-tripping", () => {
  it("prefills a form and round-trips back to the same payload", () => {
    const original = item({
      kind: "transfer",
      account_id: 2,
      transfer_to_account_id: 5,
      description: "To savings",
      amount_cents: 123456,
      amount_low_cents: 120000,
      amount_high_cents: 130000,
      slack_days: 3,
      start_date: "2026-03-01",
      end_date: "2026-12-31",
      recurrence_rule: { frequency: "monthly", interval: 2, day_of_month: 15 },
      is_confirmed: true,
    });

    const state = forecastToFormState(original);
    expect(state).toMatchObject({
      kind: "transfer",
      account_id: "2",
      transfer_to_account_id: "5",
      amount: "1234.56",
      amount_low: "1200.00",
      amount_high: "1300.00",
      slack_days: "3",
      recurrence_frequency: "monthly",
      recurrence_interval: "2",
      day_of_month: "15",
      is_confirmed: true,
    });

    const result = buildForecastPayload(state);
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.payload).toEqual({
        account_id: 2,
        transfer_to_account_id: 5,
        kind: "transfer",
        description: "To savings",
        amount_cents: 123456,
        amount_low_cents: 120000,
        amount_high_cents: 130000,
        slack_days: 3,
        start_date: "2026-03-01",
        end_date: "2026-12-31",
        recurrence_rule: { frequency: "monthly", interval: 2, day_of_month: 15 },
        is_confirmed: true,
      });
    }
  });

  it("round-trips a minimal one-off item with blank optional fields", () => {
    const state = forecastToFormState(item());
    expect(state).toMatchObject({
      transfer_to_account_id: "",
      amount: "2500.00",
      amount_low: "",
      amount_high: "",
      slack_days: "0",
      end_date: "",
      recurrence_frequency: "none",
      recurrence_interval: "1",
      day_of_month: "",
    });
    const result = buildForecastPayload(state);
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.payload).toMatchObject({
        account_id: 1,
        kind: "income",
        description: "Salary",
        amount_cents: 250000,
        amount_low_cents: null,
        amount_high_cents: null,
        slack_days: 0,
        start_date: "2026-01-01",
        end_date: null,
        recurrence_rule: null,
        is_confirmed: false,
      });
      expect(result.payload).not.toHaveProperty("transfer_to_account_id");
    }
  });
});

describe("toForecastUpdateInput", () => {
  it("sends explicit nulls so cleared fields and stale transfer targets are reset", () => {
    const result = buildForecastPayload(
      form({ kind: "expense", amount_low: "", amount_high: "", end_date: "" }),
    );
    expect(result.ok).toBe(true);
    if (!result.ok) return;

    expect(toForecastUpdateInput(result.payload)).toEqual({
      account_id: 1,
      kind: "expense",
      description: "Salary",
      amount_cents: 250000,
      amount_low_cents: null,
      amount_high_cents: null,
      slack_days: 0,
      start_date: "2026-01-01",
      end_date: null,
      recurrence_rule: null,
      is_confirmed: false,
      transfer_to_account_id: null,
    });
  });
});
