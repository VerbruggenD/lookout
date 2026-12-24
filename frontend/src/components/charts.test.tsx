import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { Envelope, ProjectionMonth } from "@/lib/api";
import { StackChart } from "./charts";

beforeAll(() => {
  // jsdom has no ResizeObserver; the chart then keeps its default width of 800px.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  // jsdom has no PointerEvent either; without it a test event carries no clientX.
  globalThis.PointerEvent ??= class extends MouseEvent {} as unknown as typeof PointerEvent;
});
afterEach(cleanup);

const envelope = (id: number, name: string, kind: Envelope["kind"], priority: number, color: string) =>
  ({ id, name, kind, priority, color, locked: false, rule_mode: "fixed", rule_value: 0, target_cents: null }) as unknown as Envelope;

const item = (envelope_id: number, balance_cents: number) => ({
  envelope_id, balance_cents, allocated_cents: 0, income_cents: 0, spent_cents: 0, rebalance_cents: 0, shortfall_cents: 0,
});

const months: ProjectionMonth[] = [
  { month: "2027-01-01", actual: true, savings_cents: 0, free_cents: 0, total_cents: 0, items: [item(1, 10_000), item(9, 5_000)] },
  { month: "2027-02-01", actual: false, savings_cents: 0, free_cents: 0, total_cents: 0, items: [item(1, 25_000), item(9, 7_000)] },
  { month: "2027-03-01", actual: false, savings_cents: 0, free_cents: 0, total_cents: 0, items: [item(1, 40_000), item(9, 9_000)] },
];
const envelopes = [envelope(1, "Trip", "savings_goal", 1, "#0ca5c9"), envelope(9, "Buffer", "buffer", 1_000_000, "#8a9ba3")];

describe("dashboard chart cursor", () => {
  it("shows today's balance on the Now point", () => {
    const plan = months.map((m) => ({ ...m, actual: false }));
    const points = [
      { month: "2026-12-01", actual: false, now: true, savings_cents: 0, free_cents: 0, total_cents: 0, items: [item(1, 4_000), item(9, 1_000)] },
      ...plan,
    ];
    render(<StackChart months={points} envelopes={envelopes} />);
    fireEvent.pointerMove(screen.getByRole("img"), { clientX: 0 });
    expect(screen.getByRole("status").textContent).toContain("Now · start of January 2027 todayTrip€40Buffer€10Total€50");
    expect(screen.getByText("Now")).toBeTruthy();
  });

  it("shows what every envelope holds in the month under the pointer", () => {
    render(<StackChart months={months} envelopes={envelopes} />);
    const chart = screen.getByRole("img");
    expect(screen.queryByRole("status")).toBeNull();

    // 800px wide: plot from x=12 to x=650, so the middle month sits at x=331.
    fireEvent.pointerMove(chart, { clientX: 331 });
    const tip = screen.getByRole("status");
    expect(tip.textContent).toContain("Start of March 2027");
    expect(tip.textContent).toContain("plan");
    expect(tip.textContent).toContain("Trip€250+€150");
    expect(tip.textContent).toContain("Buffer€70+€20");
    expect(tip.textContent).toContain("Total€320");

    fireEvent.pointerMove(chart, { clientX: 0 });
    expect(screen.getByRole("status").textContent).toContain("Start of February 2027 closedTrip€100Buffer€50Total€150");

    fireEvent.pointerLeave(chart);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("can be read with the arrow keys", () => {
    render(<StackChart months={months} envelopes={envelopes} />);
    const chart = screen.getByRole("img");
    fireEvent.keyDown(chart, { key: "ArrowRight" });
    expect(screen.getByRole("status").textContent).toContain("Start of April 2027");
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    expect(screen.getByRole("status").textContent).toContain("Start of March 2027");
    fireEvent.keyDown(chart, { key: "Escape" });
    expect(screen.queryByRole("status")).toBeNull();
  });
});
