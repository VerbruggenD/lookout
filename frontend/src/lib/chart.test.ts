import { describe, expect, it } from "vitest";
import {
  addMonthsIso,
  computeChartGeometry,
  defaultProjectionWindow,
  formatDateShort,
  formatWarning,
  shiftProjectionWindow,
} from "@/lib/chart";

describe("formatDateShort", () => {
  it("formats ISO dates without locale dependence", () => {
    expect(formatDateShort("2026-12-17")).toBe("17 Dec");
    expect(formatDateShort("2026-01-05")).toBe("5 Jan");
    expect(formatDateShort("2026-07-04")).toBe("4 Jul");
  });

  it("returns unparseable input unchanged", () => {
    expect(formatDateShort("not-a-date")).toBe("not-a-date");
    expect(formatDateShort("2026-02-30")).toBe("2026-02-30");
  });
});

describe("computeChartGeometry", () => {
  const size = { width: 400, height: 200, padding: 20 };

  it("returns null for empty points or a non-positive plot area", () => {
    expect(computeChartGeometry([], 400, 200, 20)).toBeNull();
    expect(
      computeChartGeometry(
        [
          { date: "2026-01-01", balance_cents: 1000 },
          { date: "2026-01-02", balance_cents: 2000 },
        ],
        40,
        200,
        20,
      ),
    ).toBeNull();
  });

  it("spaces points evenly and scales balances between min and max", () => {
    const geometry = computeChartGeometry(
      [
        { date: "2026-01-01", balance_cents: 1000 },
        { date: "2026-01-02", balance_cents: 2000 },
        { date: "2026-01-03", balance_cents: 3000 },
      ],
      size.width,
      size.height,
      size.padding,
    );
    expect(geometry).not.toBeNull();
    if (geometry === null) return;

    expect(geometry.min).toBe(1000);
    expect(geometry.max).toBe(3000);
    expect(geometry.coords).toEqual([
      { x: 20, y: 180, date: "2026-01-01", balance_cents: 1000 },
      { x: 200, y: 100, date: "2026-01-02", balance_cents: 2000 },
      { x: 380, y: 20, date: "2026-01-03", balance_cents: 3000 },
    ]);
    expect(geometry.path).toBe("M 20 180 L 200 100 L 380 20");
    expect(geometry.areaPath).toBe("M 20 180 L 20 180 L 200 100 L 380 20 L 380 180 Z");
  });

  it("produces 3-5 formatted y ticks ordered from high to low", () => {
    const geometry = computeChartGeometry(
      [
        { date: "2026-01-01", balance_cents: 1000 },
        { date: "2026-01-02", balance_cents: 3000 },
      ],
      size.width,
      size.height,
      size.padding,
    );
    expect(geometry).not.toBeNull();
    if (geometry === null) return;

    expect(geometry.ticks.length).toBeGreaterThanOrEqual(3);
    expect(geometry.ticks.length).toBeLessThanOrEqual(5);
    expect(geometry.ticks[0]).toEqual({ y: 20, label: "€30.00" });
    expect(geometry.ticks[geometry.ticks.length - 1]).toEqual({ y: 180, label: "€10.00" });
    for (const tick of geometry.ticks) {
      expect(tick.label).toMatch(/^€/);
    }
  });

  it("handles a flat series without dividing by zero", () => {
    const geometry = computeChartGeometry(
      [
        { date: "2026-01-01", balance_cents: 5000 },
        { date: "2026-01-02", balance_cents: 5000 },
      ],
      size.width,
      size.height,
      size.padding,
    );
    expect(geometry).not.toBeNull();
    if (geometry === null) return;

    expect(geometry.min).toBe(5000);
    expect(geometry.max).toBe(5000);
    expect(geometry.coords.every((coord) => coord.y === 100)).toBe(true);
    expect(geometry.path).toBe("M 20 100 L 380 100");
    expect(geometry.ticks).toHaveLength(3);
    expect(geometry.ticks.every((tick) => tick.label === "€50.00")).toBe(true);
    expect(geometry.path).not.toContain("NaN");
  });

  it("centers a single point and omits the area path", () => {
    const geometry = computeChartGeometry(
      [{ date: "2026-01-01", balance_cents: 5000 }],
      size.width,
      size.height,
      size.padding,
    );
    expect(geometry).not.toBeNull();
    if (geometry === null) return;

    expect(geometry.coords).toEqual([
      { x: 200, y: 100, date: "2026-01-01", balance_cents: 5000 },
    ]);
    expect(geometry.path).toBe("M 200 100");
    expect(geometry.areaPath).toBeUndefined();
  });
});

describe("formatWarning", () => {
  it("returns null when there is no warning date", () => {
    expect(formatWarning(null, 0)).toBeNull();
    expect(formatWarning(null, 50000, "Main checking")).toBeNull();
  });

  it("names the subject, floor and first date", () => {
    expect(formatWarning("2026-12-17", 0)).toBe(
      "Balance drops below €0.00 on 17 Dec.",
    );
    expect(formatWarning("2026-01-05", 250000, "Main checking balance")).toBe(
      "Main checking balance drops below €2,500.00 on 5 Jan.",
    );
  });
});

describe("projection window helpers", () => {
  it("adds months and clamps to the end of shorter months", () => {
    expect(addMonthsIso("2026-12-17", 3)).toBe("2027-03-17");
    expect(addMonthsIso("2026-11-30", 3)).toBe("2027-02-28");
    expect(addMonthsIso("2023-11-30", 3)).toBe("2024-02-29");
    expect(addMonthsIso("2026-01-31", 1)).toBe("2026-02-28");
    expect(addMonthsIso("2026-01-31", -1)).toBe("2025-12-31");
  });

  it("derives a default window from today to three months later", () => {
    expect(defaultProjectionWindow("2026-12-20")).toEqual({
      start_date: "2026-12-20",
      end_date: "2027-03-20",
    });
  });

  it("shifts a window by its inclusive length in days", () => {
    // 2026-01-01..2026-01-31 is 31 days.
    expect(shiftProjectionWindow("2026-01-01", "2026-01-31", 1)).toEqual({
      start_date: "2026-02-01",
      end_date: "2026-03-03",
    });
    expect(shiftProjectionWindow("2026-01-01", "2026-01-31", -1)).toEqual({
      start_date: "2025-12-01",
      end_date: "2025-12-31",
    });
    // Single-day window shifts one day at a time.
    expect(shiftProjectionWindow("2026-03-01", "2026-03-01", 1)).toEqual({
      start_date: "2026-03-02",
      end_date: "2026-03-02",
    });
  });

  it("leaves invalid windows unchanged", () => {
    expect(shiftProjectionWindow("2026-02-01", "2026-01-01", 1)).toEqual({
      start_date: "2026-02-01",
      end_date: "2026-01-01",
    });
  });
});
