import { describe, expect, it } from "vitest";
import type { ProjectionMonth } from "@/lib/api";
import {
  addMonths,
  formatBp,
  formatEuro,
  formatSigned,
  fromLowestPriority,
  leftToAssign,
  closeDayLabel,
  monthLong,
  periodLabel,
  monthsBetween,
  niceMax,
  parsePercentToBp,
  ruleLabel,
  spreadEvenly,
  spreadLabels,
  stackBands,
  suggestedMonthly,
  thisMonth,
  todayIso,
} from "@/lib/plan";

describe("formatting", () => {
  it("formats whole euros with a real minus sign", () => {
    expect(formatEuro(404_500)).toBe("€4,045");
    expect(formatEuro(-42_000)).toBe("−€420");
    expect(formatEuro(-20)).toBe("€0");
    expect(formatSigned(1_500)).toBe("+€15");
  });

  it("formats and parses percentages as basis points", () => {
    expect(formatBp(8000)).toBe("80%");
    expect(formatBp(1250)).toBe("12.5%");
    expect(parsePercentToBp("12,5")).toBe(1250);
    expect(parsePercentToBp("40 %")).toBe(4000);
    expect(parsePercentToBp("100.01")).toBeNull();
    expect(parsePercentToBp("abc")).toBeNull();
  });

  it("handles months without time zone shifts", () => {
    expect(monthLong("2027-01-01")).toBe("January 2027");
    expect(addMonths("2027-11-01", 3)).toBe("2028-02-01");
    expect(monthsBetween("2027-01-01", "2027-03-31")).toBe(3);
    expect(thisMonth(new Date(2026, 11, 31, 23, 30))).toBe("2026-12-01");
    expect(todayIso(new Date(2027, 0, 5))).toBe("2027-01-05");
  });

  it("labels budget months that start later than the 1st", () => {
    expect(periodLabel("2026-12-01", 1)).toBe("December 2026");
    expect(periodLabel("2026-12-01", 10)).toBe("December 2026 · 10 Dec – 9 Jan");
    expect(closeDayLabel("2026-12-01", 10)).toBe("10 January");
    expect(ruleLabel({ rule_mode: "fixed", rule_value: 145_000, target_cents: null, spend_monthly: true })).toBe(
      "€1,450 paid every month",
    );
  });

  it("suggests a monthly amount like the server", () => {
    expect(suggestedMonthly(90_000, 0, "2027-01-01", "2027-03-31")).toBe(30_000);
    expect(suggestedMonthly(90_000, 10_000, "2027-01-01", "2027-03-01")).toBe(26_667);
  });

  it("describes envelope rules", () => {
    expect(ruleLabel({ rule_mode: "percent", rule_value: 4000, target_cents: null })).toBe(
      "40% of free savings",
    );
    expect(ruleLabel({ rule_mode: "remainder", rule_value: 0, target_cents: 750_000 })).toBe(
      "Equal share of the rest · up to €7,500",
    );
  });
});

describe("rebalance presets", () => {
  const flexible = [
    { id: 1, balance_cents: 10_000 },
    { id: 2, balance_cents: 30_000 },
    { id: 9, balance_cents: 25_000 },
  ];

  it("takes a shortfall from the lowest priority first, never below zero", () => {
    const changes = fromLowestPriority(-42_000, flexible);
    expect(changes).toEqual({ 1: 0, 2: -17_000, 9: -25_000 });
    expect(leftToAssign(-42_000, changes)).toBe(0);
  });

  it("puts what cannot be covered on the lowest priority envelope", () => {
    const changes = fromLowestPriority(-80_000, flexible);
    expect(changes[9]).toBe(-25_000 - 15_000);
    expect(leftToAssign(-80_000, changes)).toBe(0);
  });

  it("gives a surplus to the lowest priority envelope", () => {
    expect(fromLowestPriority(5_000, flexible)).toEqual({ 1: 0, 2: 0, 9: 5_000 });
  });

  it("spreads evenly including leftover cents", () => {
    const changes = spreadEvenly(-1_000, [1, 2, 3]);
    expect(changes).toEqual({ 1: -334, 2: -333, 3: -333 });
    expect(leftToAssign(-1_000, changes)).toBe(0);
  });
});

describe("chart helpers", () => {
  const month = (balances: Record<number, number>): ProjectionMonth => ({
    month: "2027-01-01",
    actual: false,
    savings_cents: 0,
    free_cents: 0,
    total_cents: 0,
    items: Object.entries(balances).map(([id, balance]) => ({
      envelope_id: Number(id),
      balance_cents: balance,
      allocated_cents: 0,
      income_cents: 0,
      spent_cents: 0,
      rebalance_cents: 0,
      shortfall_cents: 0,
    })),
  });

  it("stacks balances in order and treats negatives as zero", () => {
    const bands = stackBands([month({ 1: 100, 2: -50, 3: 200 })], [1, 2, 3]);
    expect(bands.map((b) => [b.lower[0], b.upper[0]])).toEqual([
      [0, 100],
      [100, 100],
      [100, 300],
    ]);
    expect(bands[1].last).toBe(-50);
  });

  it("rounds axis maxima and spreads labels", () => {
    expect(niceMax(1_730_000)).toBe(2_000_000);
    expect(niceMax(0)).toBe(100_000);
    expect(spreadLabels([100, 95, 50], 14)).toEqual([100, 86, 50]);
  });
});
