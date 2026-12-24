import { describe, expect, it } from "vitest";
import type { Envelope, Projection, ProjectionMonth } from "./api";
import { bufferHeadroom, monthlyRoom } from "./headroom";

const envelope = (id: number, name: string, kind: Envelope["kind"], rule_mode: Envelope["rule_mode"]) =>
  ({ id, name, kind, rule_mode }) as Envelope;

const BUFFER = 99;
const TRIP = 1; // savings goal, fixed
const REST = 2; // savings goal, the rest

/** balances/allocations per month for [trip, rest, buffer]. */
function month(iso: string, actual: boolean, balance: [number, number, number], allocated: [number, number, number] = [0, 0, 0]): ProjectionMonth {
  const ids = [TRIP, REST, BUFFER];
  return {
    month: iso,
    actual,
    savings_cents: 0,
    free_cents: 0,
    total_cents: 0,
    items: ids.map((id, i) => ({
      envelope_id: id, balance_cents: balance[i], allocated_cents: allocated[i],
      income_cents: 0, spent_cents: 0, rebalance_cents: 0, shortfall_cents: 0,
    })),
  };
}

function plan(startDay = 1): Pick<Projection, "months" | "envelopes" | "month_start_day"> {
  return {
    month_start_day: startDay,
    envelopes: [envelope(TRIP, "Trip", "savings_goal", "fixed"), envelope(REST, "Rest", "savings_goal", "remainder"), envelope(BUFFER, "Buffer", "buffer", "none")],
    months: [
      month("2027-01-01", true, [0, 0, 999_999]), // closed: never used
      month("2027-02-01", false, [10_000, 0, 100_000], [10_000, 20_000, 30_000]),
      month("2027-03-01", false, [20_000, 0, 60_000], [10_000, 15_000, 5_000]), // a bill in March
      month("2027-04-01", false, [30_000, 0, 90_000], [10_000, 20_000, 30_000]),
      month("2027-05-01", false, [40_000, 0, 120_000], [10_000, 20_000, 30_000]),
    ],
  };
}

const expense = (dayIso: string, cents: number, envelopeId: number | null = BUFFER) =>
  ({ dayIso, direction: "out" as const, envelopeId, cents });

describe("buffer headroom for a one-time expense", () => {
  it("shows Buffer in that month, its lowest point after, and what it keeps", () => {
    expect(bufferHeadroom(plan(), expense("2027-02-14", 25_000))).toEqual({
      status: "ok", month: "2027-02-01", bufferCents: 100_000, lowestCents: 60_000, lowestMonth: "2027-03-01",
      afterCents: 35_000, payer: null, coverCents: 0,
    });
  });

  it("only looks at months from the expense on", () => {
    const h = bufferHeadroom(plan(), expense("2027-04-02", 25_000));
    expect(h).toMatchObject({ bufferCents: 90_000, lowestCents: 90_000, lowestMonth: "2027-04-01", afterCents: 65_000 });
  });

  it("warns with a negative result when the headroom is not enough", () => {
    expect(bufferHeadroom(plan(), expense("2027-02-14", 80_000))).toMatchObject({ afterCents: -20_000 });
  });

  it("treats an expense without envelope like one from Buffer", () => {
    expect(bufferHeadroom(plan(), expense("2027-02-14", 25_000, null))).toMatchObject({ afterCents: 35_000 });
  });

  it("ignores a negative or missing amount", () => {
    expect(bufferHeadroom(plan(), expense("2027-02-14", -5))).toMatchObject({ afterCents: 60_000 });
  });

  it("shows what another envelope keeps and what Buffer must cover", () => {
    // Trip holds 20,000 at its lowest from March; a 50,000 expense leaves it 30,000 short.
    expect(bufferHeadroom(plan(), expense("2027-03-20", 50_000, TRIP))).toEqual({
      status: "ok", month: "2027-03-01", bufferCents: 60_000, lowestCents: 60_000, lowestMonth: "2027-03-01",
      afterCents: 30_000, payer: { name: "Trip", lowestCents: 20_000, afterCents: -30_000 }, coverCents: 30_000,
    });
  });

  it("needs no cover when the envelope can pay", () => {
    expect(bufferHeadroom(plan(), expense("2027-03-20", 15_000, TRIP))).toMatchObject({ coverCents: 0, afterCents: 60_000 });
  });

  it("follows the month start day", () => {
    // 5 March belongs to February when months start on the 10th.
    expect(bufferHeadroom(plan(10), expense("2027-03-05", 0))).toMatchObject({ month: "2027-02-01", bufferCents: 100_000 });
  });

  it("says when a date is already closed or beyond the plan", () => {
    expect(bufferHeadroom(plan(), expense("2027-01-20", 1))).toEqual({ status: "past", month: "2027-01-01" });
    expect(bufferHeadroom(plan(), expense("2026-06-01", 1))).toEqual({ status: "past", month: "2026-06-01" });
    expect(bufferHeadroom(plan(), expense("2027-08-01", 1))).toEqual({ status: "beyond", month: "2027-08-01", lastMonth: "2027-05-01" });
  });

  it("gives nothing without a date, a buffer or planned months", () => {
    expect(bufferHeadroom(plan(), expense("", 1))).toBeNull();
    expect(bufferHeadroom({ ...plan(), envelopes: [] }, expense("2027-02-14", 1))).toBeNull();
    expect(bufferHeadroom({ ...plan(), months: [] }, expense("2027-02-14", 1))).toBeNull();
  });
});

describe("buffer headroom for a one-time income", () => {
  const income = (envelopeId: number | null) => ({ dayIso: "2027-02-25", direction: "in" as const, envelopeId, cents: 40_000 });

  it("cannot say what Buffer gets when the waterfall splits it", () => {
    expect(bufferHeadroom(plan(), income(null))).toMatchObject({ afterCents: null, lowestCents: 60_000 });
  });

  it("adds an income for Buffer to every month after", () => {
    expect(bufferHeadroom(plan(), income(BUFFER))).toMatchObject({ afterCents: 100_000 });
  });

  it("leaves Buffer alone for an income to another envelope", () => {
    expect(bufferHeadroom(plan(), income(TRIP))).toMatchObject({ afterCents: 60_000, payer: null });
  });
});

describe("monthly room for a purchase", () => {
  it("is what Buffer and the rest envelopes receive, at its lowest month", () => {
    expect(monthlyRoom(plan(), "2027-02-01", "2027-05-01")).toEqual({ month: "2027-03-01", cents: 20_000 });
    expect(monthlyRoom(plan(), "2027-04-01", "2027-05-01")).toEqual({ month: "2027-04-01", cents: 50_000 });
  });

  it("skips closed months and is null outside the plan", () => {
    expect(monthlyRoom(plan(), "2027-01-01", "2027-01-01")).toBeNull();
    expect(monthlyRoom(plan(), "2028-01-01", "2028-02-01")).toBeNull();
  });
});
