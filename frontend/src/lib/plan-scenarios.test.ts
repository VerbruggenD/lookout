import { describe, expect, it } from "vitest";
import type { Envelope } from "./api";
import {
  addMonths,
  closeDayLabel,
  formatEuro,
  formatSigned,
  fromLowestPriority,
  goalEndLabel,
  leftToAssign,
  monthDetail,
  nearestIndex,
  pointLabel,
  pointShort,
  withNow,
  monthsBetween,
  periodLabel,
  periodOf,
  ruleLabel,
  spreadEvenly,
  startingPoint,
  startLabel,
  suggestedMonthly,
  sumChanges,
} from "./plan";

type Kind = Envelope["kind"];
const env = (kind: Kind, balance: number, opening = 0) => ({ kind, balance_cents: balance, opening_balance_cents: opening });

describe("budget months", () => {
  it.each([
    ["2027-01-09", 10, "2026-12-01"],
    ["2027-01-10", 10, "2027-01-01"],
    ["2026-12-27", 10, "2026-12-01"],
    ["2027-01-07", 10, "2026-12-01"],
    ["2027-01-01", 1, "2027-01-01"],
    ["2027-03-31", 1, "2027-03-01"],
    ["2027-03-27", 28, "2027-02-01"],
    ["2027-03-28", 28, "2027-03-01"],
  ])("%s with months starting on day %i belongs to %s", (day, start, month) => {
    expect(periodOf(day, start)).toBe(month);
  });

  it("labels the period and the close day across the new year", () => {
    expect(periodLabel("2026-12-01", 10)).toBe("December 2026 · 10 Dec – 9 Jan");
    expect(closeDayLabel("2026-12-01", 10)).toBe("10 January");
    expect(periodLabel("2027-01-01", 1)).toBe("January 2027");
    expect(closeDayLabel("2027-01-01", 1)).toBe("1 February");
  });

  it("counts months like the server, both ends included", () => {
    expect(monthsBetween("2027-01-01", "2027-03-20")).toBe(3);
    expect(monthsBetween("2026-11-01", "2027-02-01")).toBe(4);
    expect(addMonths("2026-11-01", 3)).toBe("2027-02-01");
    expect(addMonths("2027-01-01", -1)).toBe("2026-12-01");
  });

  it("suggests nothing more when the target is already saved", () => {
    expect(suggestedMonthly(90_000, 90_000, "2027-01-01", "2027-03-20")).toBe(0);
    expect(suggestedMonthly(90_000, 100_000, "2027-01-01", "2027-03-20")).toBe(0);
    expect(suggestedMonthly(10_000, 0, "2027-01-01", "2027-03-20")).toBe(3_334);
  });
});

describe("goal end labels", () => {
  const goal = (target_date: string | null, kind: Kind = "savings_goal") => ({ kind, target_date });

  it("says in which month a goal ends", () => {
    expect(goalEndLabel(goal("2027-07-15"), "2027-01-01", 1)).toBe("Ends in July 2027");
    expect(goalEndLabel(goal("2027-01-20"), "2027-01-01", 1)).toBe("Ends in January 2027");
  });

  it("follows the month start day", () => {
    expect(goalEndLabel(goal("2027-08-05"), "2027-01-01", 10)).toBe("Ends in July 2027");
  });

  it("waits for the close once the month is over", () => {
    expect(goalEndLabel(goal("2026-12-20"), "2027-01-01", 1)).toBe("Ends with the December 2026 close");
  });

  it("covers purchases and nothing else", () => {
    expect(goalEndLabel(goal("2027-03-20", "one_time_purchase"), "2027-01-01", 1)).toBe("Ends in March 2027");
    expect(goalEndLabel(goal("2027-03-20", "fixed_costs"), "2027-01-01", 1)).toBeNull();
    expect(goalEndLabel(goal(null), "2027-01-01", 1)).toBeNull();
  });
});

describe("rule labels", () => {
  const rule = (rule_mode: Envelope["rule_mode"], rule_value: number, target_cents: number | null = null, spend_monthly = false) => ({
    rule_mode, rule_value, target_cents, spend_monthly,
  });

  it("describes every rule", () => {
    expect(ruleLabel(rule("fixed", 30_000))).toBe("€300 / month");
    expect(ruleLabel(rule("fixed", 0))).toBe("Nothing monthly");
    expect(ruleLabel(rule("fixed", 0, 90_000))).toBe("Nothing monthly · up to €900");
    expect(ruleLabel(rule("percent", 4_000))).toBe("40% of free savings");
    expect(ruleLabel(rule("remainder", 0, 750_000))).toBe("Equal share of the rest · up to €7,500");
    expect(ruleLabel(rule("none", 0))).toBe("Takes what is left over");
    expect(ruleLabel(rule("fixed", 145_000, null, true))).toBe("€1,450 paid every month");
  });
});

describe("money formatting", () => {
  it("uses a real minus sign and signs changes", () => {
    expect(formatEuro(-12_345)).toBe("−€123");
    expect(formatSigned(5_000)).toBe("+€50");
    expect(formatSigned(-5_000)).toBe("−€50");
  });
});

describe("starting point", () => {
  it("puts what envelopes do not hold in the buffer", () => {
    const point = startingPoint([400_000, 600_000], [env("savings_goal", 300_000), env("buffer", 0)]);
    expect(point).toEqual({
      ready: true, totalCents: 1_000_000, inEnvelopesCents: 300_000, toBufferCents: 700_000,
      bufferOpeningCents: 700_000, overCommitted: false,
    });
  });

  it("is not ready without accounts or with an unreadable balance", () => {
    expect(startingPoint([], [env("buffer", 0)]).ready).toBe(false);
    expect(startingPoint([100, null], [env("buffer", 0)]).ready).toBe(false);
  });

  it("keeps transfers already on the buffer", () => {
    // The buffer received EUR 60 from a deleted envelope; its opening balance makes up the rest.
    const point = startingPoint([100_000], [env("buffer", 6_000, 0)]);
    expect(point.toBufferCents).toBe(100_000);
    expect(point.bufferOpeningCents).toBe(94_000);
  });

  it("can be set again: the old opening balance does not count twice", () => {
    const point = startingPoint([120_000], [env("buffer", 100_000, 100_000)]);
    expect(point.bufferOpeningCents).toBe(120_000);
  });

  it("warns when envelopes hold more than the bank", () => {
    const point = startingPoint([100_000], [env("savings_goal", 150_000), env("buffer", 0)]);
    expect(point.overCommitted).toBe(true);
    expect(point.toBufferCents).toBe(-50_000);
  });

  it("counts negative envelopes and an overdrawn account", () => {
    const point = startingPoint([-20_000, 50_000], [env("fixed_costs", -10_000), env("buffer", 0)]);
    expect(point.totalCents).toBe(30_000);
    expect(point.toBufferCents).toBe(40_000);
  });
});

describe("rebalancing", () => {
  const flexible = [
    { id: 1, balance_cents: 50_000 },
    { id: 2, balance_cents: 10_000 },
    { id: 3, balance_cents: 0 },
  ];

  it("leaves nothing to assign once the presets are applied", () => {
    for (const difference of [-70_000, -1, 0, 1, 33_333]) {
      expect(leftToAssign(difference, fromLowestPriority(difference, flexible))).toBe(0);
      expect(leftToAssign(difference, spreadEvenly(difference, [1, 2, 3]))).toBe(0);
    }
  });

  it("takes a shortfall from the lowest priority with money first", () => {
    expect(fromLowestPriority(-15_000, flexible)).toEqual({ 1: -5_000, 2: -10_000, 3: 0 });
  });

  it("puts what nobody can cover on the lowest priority envelope", () => {
    expect(fromLowestPriority(-80_000, flexible)).toEqual({ 1: -50_000, 2: -10_000, 3: -20_000 });
  });

  it("does nothing without flexible envelopes", () => {
    expect(fromLowestPriority(-5_000, [])).toEqual({});
    expect(spreadEvenly(-5_000, [])).toEqual({});
    expect(sumChanges({})).toBe(0);
  });

  it("spreads negative amounts with the extra cents on the first envelopes", () => {
    expect(spreadEvenly(-100, [1, 2, 3])).toEqual({ 1: -34, 2: -33, 3: -33 });
  });
});

describe("start labels", () => {
  const env = (start_date: string | null, spend_monthly = false, kind: Kind = "savings_goal") => ({ kind, start_date, spend_monthly });

  it("shows when saving starts while that lies ahead", () => {
    expect(startLabel(env("2027-04-15"), "2027-01-01", 1)).toBe("Starts saving in April 2027");
    expect(startLabel(env("2027-06-01", true, "fixed_costs"), "2027-01-01", 1)).toBe("First paid in June 2027");
  });

  it("follows the month start day", () => {
    expect(startLabel(env("2027-02-05"), "2027-01-01", 10)).toBeNull(); // 5 Feb is still January
    expect(startLabel(env("2027-02-10"), "2027-01-01", 10)).toBe("Starts saving in February 2027");
  });

  it("disappears once saving has started or without a date", () => {
    expect(startLabel(env("2027-01-20"), "2027-01-01", 1)).toBeNull();
    expect(startLabel(env("2026-05-01"), "2027-01-01", 1)).toBeNull();
    expect(startLabel(env(null), "2027-01-01", 1)).toBeNull();
    expect(startLabel(env("2027-05-01", false, "buffer"), "2027-01-01", 1)).toBeNull();
  });
});

describe("chart cursor", () => {
  it("snaps to the nearest month and stays inside the chart", () => {
    // 13 months over 600px starting at x=12: one month every 50px.
    expect(nearestIndex(12, 12, 600, 13)).toBe(0);
    expect(nearestIndex(36, 12, 600, 13)).toBe(0);
    expect(nearestIndex(38, 12, 600, 13)).toBe(1);
    expect(nearestIndex(612, 12, 600, 13)).toBe(12);
    expect(nearestIndex(-50, 12, 600, 13)).toBe(0);
    expect(nearestIndex(5_000, 12, 600, 13)).toBe(12);
    expect(nearestIndex(300, 12, 600, 1)).toBe(0);
    expect(nearestIndex(300, 12, 0, 13)).toBe(0);
    expect(nearestIndex(Number.NaN, 12, 600, 13)).toBeNull(); // an event without a position
  });

  const item = (envelope_id: number, balance_cents: number) => ({
    envelope_id, balance_cents, allocated_cents: 0, income_cents: 0, spent_cents: 0, rebalance_cents: 0, shortfall_cents: 0,
  });
  const months = [
    { month: "2027-01-01", actual: true, savings_cents: 0, free_cents: 0, total_cents: 0, items: [item(1, 10_000), item(9, 5_000)] },
    { month: "2027-02-01", actual: false, savings_cents: 0, free_cents: 0, total_cents: 0, items: [item(1, 25_000), item(2, 3_000), item(9, -1_000)] },
    { month: "2027-03-01", actual: false, savings_cents: 0, free_cents: 0, total_cents: 0, items: [item(2, 6_000), item(9, 4_000)] },
  ];
  const envelopes = [
    { id: 1, name: "Trip", color: "#111111" },
    { id: 2, name: "Car", color: "#222222" },
    { id: 9, name: "Buffer", color: "#999999" },
  ];

  it("lists every envelope of the month with its change, in chart order", () => {
    expect(monthDetail(months, 1, envelopes)).toEqual({
      month: "2027-02-01",
      actual: false,
      now: false,
      label: "Start of March 2027",
      rows: [
        { envelopeId: 1, name: "Trip", color: "#111111", balanceCents: 25_000, changeCents: 15_000 },
        { envelopeId: 2, name: "Car", color: "#222222", balanceCents: 3_000, changeCents: 3_000 },
        { envelopeId: 9, name: "Buffer", color: "#999999", balanceCents: -1_000, changeCents: -6_000 },
      ],
      totalCents: 27_000,
    });
  });

  it("shows no change in the first month and marks closed months", () => {
    const first = monthDetail(months, 0, envelopes)!;
    expect(first.actual).toBe(true);
    expect(first.rows.map((r) => r.changeCents)).toEqual([0, 0]);
  });

  it("leaves out envelopes that are not in that month, such as a finished goal", () => {
    expect(monthDetail(months, 2, envelopes)!.rows.map((r) => r.name)).toEqual(["Car", "Buffer"]);
  });

  it("gives nothing outside the months", () => {
    expect(monthDetail(months, 3, envelopes)).toBeNull();
    expect(monthDetail([], 0, envelopes)).toBeNull();
  });
});

describe("chart points are month starts", () => {
  const item = (envelope_id: number, balance_cents: number) => ({
    envelope_id, balance_cents, allocated_cents: 0, income_cents: 0, spent_cents: 0, rebalance_cents: 0, shortfall_cents: 0,
  });
  const plan = (iso: string, actual: boolean, total: number) => ({
    month: iso, actual, savings_cents: 0, free_cents: 0, total_cents: total, items: [item(9, total)],
  });

  it("starts with today's balances when nothing is closed yet", () => {
    // The user's case: EUR 11,140.60 now; December saves 3,935.50 and spends 800.
    const months = [plan("2026-12-01", false, 1_427_610), plan("2027-01-01", false, 1_821_160)];
    const points = withNow(months, [{ id: 9, balance_cents: 1_114_060 }], "2026-12-01");
    expect(points.map((p) => [pointShort(p), p.total_cents])).toEqual([
      ["Now", 1_114_060],
      ["Jan", 1_427_610],
      ["Feb", 1_821_160],
    ]);
    expect(pointLabel(points[0])).toBe("Now · start of December 2026");
    expect(pointLabel(points[1])).toBe("Start of January 2027");
    const january = monthDetail(points, 1, [{ id: 9, name: "Buffer", color: "#8a9ba3" }])!;
    expect(january.rows[0].changeCents).toBe(393_550 - 80_000); // December's income minus its spending
  });

  it("adds no Now point after a close: the last closed month ends there", () => {
    const months = [plan("2026-11-01", true, 1_000_000), plan("2026-12-01", false, 1_300_000)];
    expect(withNow(months, [{ id: 9, balance_cents: 1_000_000 }], "2026-12-01")).toBe(months);
    expect(pointLabel(months[0])).toBe("Start of December 2026");
  });

  it("puts every envelope in the Now point", () => {
    const [now] = withNow([plan("2027-01-01", false, 0)], [{ id: 1, balance_cents: 500 }, { id: 9, balance_cents: -200 }], "2027-01-01");
    expect(now).toMatchObject({ month: "2026-12-01", now: true, actual: false, total_cents: 300 });
    expect(now.items.map((i) => [i.envelope_id, i.balance_cents])).toEqual([[1, 500], [9, -200]]);
  });
});
