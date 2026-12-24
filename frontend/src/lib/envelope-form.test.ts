import { describe, expect, it } from "vitest";
import { asksSaved, bufferAfter, buildEnvelope, EMPTY_FORM, purchaseSuggestion, type EnvelopeForm } from "./envelope-form";

const FIRST = "2027-01-01";
const form = (changes: Partial<EnvelopeForm>): EnvelopeForm => ({ ...EMPTY_FORM, name: "Test", ...changes });

function plan(changes: Partial<EnvelopeForm>) {
  const built = buildEnvelope(form(changes), FIRST);
  if (!built.ok) throw new Error(`expected a plan, got: ${built.error}`);
  return built.plan;
}

function envelopeOf(changes: Partial<EnvelopeForm>) {
  const p = plan(changes);
  if (p.kind !== "envelope") throw new Error("expected an envelope");
  return p;
}

function errorOf(changes: Partial<EnvelopeForm>): string {
  const built = buildEnvelope(form(changes), FIRST);
  if (built.ok) throw new Error("expected an error");
  return built.error;
}

describe("names", () => {
  it("needs a name and trims it", () => {
    expect(errorOf({ name: "   " })).toBe("Give it a name");
    expect(envelopeOf({ name: "  Car  " }).envelope.name).toBe("Car");
  });
});

describe("money already saved", () => {
  it("is asked for goals, purchases and bill envelopes, not for loans or income", () => {
    expect(asksSaved({ type: "savings_goal", payMonthly: true })).toBe(true);
    expect(asksSaved({ type: "one_time_purchase", payMonthly: true })).toBe(true);
    expect(asksSaved({ type: "fixed_costs", payMonthly: false })).toBe(true);
    expect(asksSaved({ type: "fixed_costs", payMonthly: true })).toBe(false);
    expect(asksSaved({ type: "one_time_income", payMonthly: false })).toBe(false);
  });

  it("lets a goal hold existing money without saving more", () => {
    const { envelope } = envelopeOf({ saved: "5000" });
    expect(envelope).toMatchObject({ kind: "savings_goal", rule_mode: "fixed", rule_value: 0, from_buffer_cents: 500_000 });
  });

  it("treats an empty field as nothing saved", () => {
    expect(envelopeOf({ amount: "100" }).envelope.from_buffer_cents).toBe(0);
  });

  it("accepts European and US notation", () => {
    expect(envelopeOf({ saved: "1.234,56" }).envelope.from_buffer_cents).toBe(123_456);
    expect(envelopeOf({ saved: "1,234.56" }).envelope.from_buffer_cents).toBe(123_456);
  });

  it("refuses negative or unreadable amounts", () => {
    expect(errorOf({ saved: "-10" })).toMatch(/already saved/);
    expect(errorOf({ saved: "abc" })).toMatch(/already saved/);
    expect(errorOf({ saved: "1.2.3,4,5" })).toMatch(/already saved/);
  });

  it("comes out of Buffer: the dialog shows what Buffer keeps", () => {
    expect(bufferAfter(form({ saved: "300" }), 100_000)).toBe(70_000);
    expect(bufferAfter(form({ saved: "1500" }), 100_000)).toBe(-50_000);
    expect(bufferAfter(form({ saved: "" }), 100_000)).toBeNull();
    expect(bufferAfter(form({ saved: "0" }), 100_000)).toBeNull();
    expect(bufferAfter(form({ saved: "abc" }), 100_000)).toBeNull();
    expect(bufferAfter(form({ type: "fixed_costs", payMonthly: true, saved: "300" }), 100_000)).toBeNull();
  });

  it("is ignored for a loan even when something was typed before switching", () => {
    const { envelope } = envelopeOf({ type: "fixed_costs", payMonthly: true, amount: "1450", saved: "999" });
    expect(envelope.from_buffer_cents).toBe(0);
  });
});

describe("fixed costs", () => {
  it("creates a loan paid every month", () => {
    const p = envelopeOf({ type: "fixed_costs", payMonthly: true, amount: "1450" });
    expect(p.envelope).toMatchObject({ kind: "fixed_costs", rule_mode: "fixed", rule_value: 145_000, spend_monthly: true });
    expect(p.planned).toEqual([]);
  });

  it("needs a monthly amount above zero", () => {
    expect(errorOf({ type: "fixed_costs", amount: "" })).toBe("Enter the monthly amount");
    expect(errorOf({ type: "fixed_costs", amount: "0" })).toBe("Enter the monthly amount");
    expect(errorOf({ type: "fixed_costs", amount: "-5" })).toBe("Enter the monthly amount");
  });

  it("adds the yearly bill of a bills envelope", () => {
    const p = envelopeOf({
      type: "fixed_costs", payMonthly: false, amount: "110", saved: "400",
      billAmount: "1300", billDate: "2027-06-15", billRepeat: "yearly",
    });
    expect(p.envelope).toMatchObject({ spend_monthly: false, from_buffer_cents: 40_000 });
    expect(p.planned).toEqual([
      { direction: "out", title: "Test bill", amount_cents: 130_000, date: "2027-06-15", repeat: "yearly", end_date: null },
    ]);
  });

  it("needs both bill amount and date, or neither", () => {
    expect(errorOf({ type: "fixed_costs", payMonthly: false, amount: "110", billAmount: "1300" })).toMatch(/bill/);
    expect(errorOf({ type: "fixed_costs", payMonthly: false, amount: "110", billDate: "2027-06-15" })).toMatch(/bill/);
    expect(envelopeOf({ type: "fixed_costs", payMonthly: false, amount: "110" }).planned).toEqual([]);
  });

  it("drops the bill of a loan", () => {
    const p = envelopeOf({ type: "fixed_costs", payMonthly: true, amount: "1450", billAmount: "1300", billDate: "2027-06-15" });
    expect(p.planned).toEqual([]);
  });
});

describe("savings goals", () => {
  it("saves a fixed amount", () => {
    expect(envelopeOf({ amount: "300" }).envelope).toMatchObject({ rule_mode: "fixed", rule_value: 30_000 });
  });

  it("saves nothing monthly when the amount is empty or zero", () => {
    expect(envelopeOf({ amount: "" }).envelope.rule_value).toBe(0);
    expect(envelopeOf({ amount: "0" }).envelope.rule_value).toBe(0);
  });

  it("refuses a negative or unreadable monthly amount", () => {
    expect(errorOf({ amount: "-300" })).toMatch(/monthly amount/);
    expect(errorOf({ amount: "lots" })).toMatch(/monthly amount/);
  });

  it("takes a percentage of free savings", () => {
    expect(envelopeOf({ mode: "percent", percent: "40 %" }).envelope).toMatchObject({ rule_mode: "percent", rule_value: 4_000 });
    expect(envelopeOf({ mode: "percent", percent: "12,5" }).envelope.rule_value).toBe(1_250);
  });

  it("refuses percentages outside 0.01 to 100", () => {
    for (const percent of ["", "0", "100.01", "150", "abc", "-5"]) {
      expect(errorOf({ mode: "percent", percent })).toMatch(/percentage/);
    }
  });

  it("shares the rest without a value", () => {
    expect(envelopeOf({ mode: "remainder", amount: "300" }).envelope).toMatchObject({ rule_mode: "remainder", rule_value: 0 });
  });

  it("stores the goal date so the envelope ends after that month", () => {
    const p = envelopeOf({ amount: "300", date: "2027-07-15" });
    expect(p.envelope.target_date).toBe("2027-07-15");
    expect(p.milestone).toBeUndefined();
  });

  it("adds a milestone when target and date are both given", () => {
    const p = envelopeOf({ name: "Vacation", amount: "300", target: "3000", date: "2027-07-15" });
    expect(p.envelope).toMatchObject({ target_cents: 300_000, target_date: "2027-07-15" });
    expect(p.milestone).toEqual({ title: "Vacation", date: "2027-07-15", amount_cents: 300_000 });
  });

  it("caps at a target without a date", () => {
    const p = envelopeOf({ mode: "remainder", target: "7500" });
    expect(p.envelope.target_cents).toBe(750_000);
    expect(p.envelope.target_date).toBeUndefined();
  });

  it("refuses an invalid or zero target", () => {
    expect(errorOf({ target: "0" })).toBe("The target is not a valid amount");
    expect(errorOf({ target: "x" })).toBe("The target is not a valid amount");
  });
});

describe("one-time purchases", () => {
  const phone = { type: "one_time_purchase" as const, name: "Phone", target: "900", date: "2027-03-20" };

  it("suggests a monthly amount from price, date and what is saved", () => {
    expect(purchaseSuggestion(form(phone), FIRST)).toBe(30_000);
    expect(purchaseSuggestion(form({ ...phone, saved: "300" }), FIRST)).toBe(20_000);
    expect(purchaseSuggestion(form({ ...phone, saved: "900" }), FIRST)).toBe(0);
    expect(purchaseSuggestion(form({ ...phone, date: "" }), FIRST)).toBeNull();
    expect(purchaseSuggestion(form({ ...phone, type: "savings_goal" }), FIRST)).toBeNull();
  });

  it("uses the suggestion when no monthly amount is typed", () => {
    const p = envelopeOf(phone);
    expect(p.envelope).toMatchObject({ rule_value: 30_000, target_cents: 90_000, target_date: "2027-03-20" });
    expect(p.milestone).toEqual({ title: "Buy Phone", date: "2027-03-20", amount_cents: 90_000 });
    expect(p.planned).toEqual([
      { direction: "out", title: "Buy Phone", amount_cents: 90_000, date: "2027-03-20", repeat: "none", end_date: null },
    ]);
  });

  it("works when the purchase is already paid for", () => {
    const p = envelopeOf({ ...phone, saved: "900" });
    expect(p.envelope).toMatchObject({ rule_value: 0, from_buffer_cents: 90_000 });
  });

  it("keeps a typed monthly amount, also zero", () => {
    expect(envelopeOf({ ...phone, amount: "50" }).envelope.rule_value).toBe(5_000);
    expect(envelopeOf({ ...phone, amount: "0" }).envelope.rule_value).toBe(0);
  });

  it("needs a price and a date", () => {
    expect(errorOf({ ...phone, target: "" })).toBe("Enter the price and the date");
    expect(errorOf({ ...phone, target: "0" })).toBe("Enter the price and the date");
    expect(errorOf({ ...phone, date: "" })).toBe("Enter the price and the date");
  });

  it("refuses an unreadable monthly amount", () => {
    expect(errorOf({ ...phone, amount: "-1" })).toBe("The monthly amount is not valid");
  });

  it("asks the full price when bought this month", () => {
    expect(envelopeOf({ ...phone, date: "2027-01-25" }).envelope.rule_value).toBe(90_000);
  });
});

describe("one-time income", () => {
  const bonus = { type: "one_time_income" as const, name: " Holiday pay ", amount: "2400", date: "2027-05-25" };

  it("goes to the waterfall by default", () => {
    expect(plan(bonus)).toEqual({
      kind: "income",
      planned: {
        title: "Holiday pay", direction: "in", amount_cents: 240_000, date: "2027-05-25",
        envelope_id: null, repeat: "none", end_date: null,
      },
    });
  });

  it("can go straight to one envelope", () => {
    const p = plan({ ...bonus, incomeTo: "7" });
    expect(p.kind === "income" && p.planned.envelope_id).toBe(7);
  });

  it("needs an amount above zero and a date", () => {
    expect(errorOf({ ...bonus, amount: "" })).toBe("Enter an amount and a date");
    expect(errorOf({ ...bonus, amount: "0" })).toBe("Enter an amount and a date");
    expect(errorOf({ ...bonus, date: "" })).toBe("Enter an amount and a date");
  });
});

describe("start saving date", () => {
  it("is sent when given and left out otherwise", () => {
    expect(envelopeOf({ amount: "100", startDate: "2027-04-01" }).envelope.start_date).toBe("2027-04-01");
    expect(envelopeOf({ amount: "100" }).envelope.start_date).toBeUndefined();
  });

  it("works for every envelope type, a loan included", () => {
    const loan = envelopeOf({ type: "fixed_costs", payMonthly: true, amount: "1450", startDate: "2027-06-01" });
    expect(loan.envelope).toMatchObject({ start_date: "2027-06-01", spend_monthly: true });
    const phone = envelopeOf({ type: "one_time_purchase", target: "900", date: "2027-06-20", startDate: "2027-04-01" });
    expect(phone.envelope.start_date).toBe("2027-04-01");
  });

  it("must not come after the goal or purchase date", () => {
    expect(errorOf({ amount: "100", date: "2027-05-01", startDate: "2027-06-01" })).toBe("Start saving before the goal date");
    expect(errorOf({ type: "one_time_purchase", target: "900", date: "2027-05-01", startDate: "2027-06-01" })).toBe(
      "Start saving before the goal date",
    );
    expect(envelopeOf({ amount: "100", date: "2027-05-01", startDate: "2027-05-01" }).envelope.start_date).toBe("2027-05-01");
  });

  it("does not compare a bills envelope with an unrelated date", () => {
    const p = envelopeOf({ type: "fixed_costs", payMonthly: false, amount: "110", date: "2027-01-01", startDate: "2027-03-01" });
    expect(p.envelope.start_date).toBe("2027-03-01");
  });

  it("is ignored for a one-time income", () => {
    const p = plan({ type: "one_time_income", amount: "100", date: "2027-05-25", startDate: "2027-06-01" });
    expect(p.kind).toBe("income");
  });

  it("makes a purchase suggestion count from the start", () => {
    const phone = form({ type: "one_time_purchase", target: "900", date: "2027-06-20" });
    expect(purchaseSuggestion(phone, FIRST)).toBe(15_000); // January to June: 6 months
    expect(purchaseSuggestion({ ...phone, startDate: "2027-04-10" }, FIRST)).toBe(30_000); // April to June
    expect(purchaseSuggestion({ ...phone, startDate: "2026-06-01" }, FIRST)).toBe(15_000); // past start: from now
  });
});
