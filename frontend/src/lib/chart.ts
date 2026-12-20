// Pure projection-chart and date-window helpers. No React or DOM access so the
// geometry can be unit-tested directly.

import { formatCents } from "@/lib/money";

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

const TICK_COUNT = 4;

export type ChartPointInput = {
  date: string;
  balance_cents: number;
};

export type ChartTick = {
  y: number;
  label: string;
};

export type ChartCoord = {
  x: number;
  y: number;
  date: string;
  balance_cents: number;
};

export type ChartGeometry = {
  path: string;
  areaPath?: string;
  min: number;
  max: number;
  ticks: ChartTick[];
  coords: ChartCoord[];
};

export type ProjectionWindow = {
  start_date: string;
  end_date: string;
};

function parseIsoParts(iso: string): { year: number; month: number; day: number } | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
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

function formatIsoUtc(date: Date): string {
  const year = String(date.getUTCFullYear()).padStart(4, "0");
  const month = String(date.getUTCMonth() + 1).padStart(2, "0");
  const day = String(date.getUTCDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

/** Format a date-only ISO string without locale dependence, e.g. "2026-12-17" -> "17 Dec". */
export function formatDateShort(iso: string): string {
  const parts = parseIsoParts(iso);
  if (parts === null) return iso;
  return `${parts.day} ${MONTH_ABBREVIATIONS[parts.month - 1]}`;
}

/**
 * Turn an already regularly sampled series into SVG coordinates and paths.
 *
 * Points are placed evenly across the plot area (the time sampling is already
 * regular), balances scale from min (bottom) to max (top). A flat series sits
 * at mid-height instead of dividing by zero. Returns null for empty input or a
 * non-positive plot area.
 */
export function computeChartGeometry(
  points: ChartPointInput[],
  width: number,
  height: number,
  padding: number,
): ChartGeometry | null {
  if (points.length === 0) return null;
  const plotWidth = width - padding * 2;
  const plotHeight = height - padding * 2;
  if (!(plotWidth > 0) || !(plotHeight > 0)) return null;

  let min = points[0].balance_cents;
  let max = points[0].balance_cents;
  for (const point of points) {
    if (point.balance_cents < min) min = point.balance_cents;
    if (point.balance_cents > max) max = point.balance_cents;
  }
  const range = max - min;

  const yForValue = (value: number): number =>
    range === 0
      ? padding + plotHeight / 2
      : padding + ((max - value) / range) * plotHeight;
  const xForIndex = (index: number): number =>
    points.length === 1
      ? padding + plotWidth / 2
      : padding + (index / (points.length - 1)) * plotWidth;

  const coords: ChartCoord[] = points.map((point, index) => ({
    x: round2(xForIndex(index)),
    y: round2(yForValue(point.balance_cents)),
    date: point.date,
    balance_cents: point.balance_cents,
  }));

  const path = coords
    .map((coord, index) => `${index === 0 ? "M" : "L"} ${coord.x} ${coord.y}`)
    .join(" ");

  const baselineY = round2(height - padding);
  const areaPath =
    coords.length >= 2
      ? `M ${coords[0].x} ${baselineY} ${coords
          .map((coord) => `L ${coord.x} ${coord.y}`)
          .join(" ")} L ${coords[coords.length - 1].x} ${baselineY} Z`
      : undefined;

  const ticks: ChartTick[] = [];
  if (range === 0) {
    // Flat series: keep three grid labels at top, middle and bottom, all showing
    // the single value rather than inventing a range.
    for (const fraction of [0, 0.5, 1]) {
      ticks.push({
        y: round2(padding + fraction * plotHeight),
        label: formatCents(min),
      });
    }
  } else {
    for (let index = 0; index < TICK_COUNT; index += 1) {
      const value = max - (range * index) / (TICK_COUNT - 1);
      ticks.push({
        y: round2(yForValue(value)),
        label: formatCents(Math.round(value)),
      });
    }
  }

  return { path, areaPath, min, max, ticks, coords };
}

/**
 * Low-balance warning sentence for one series, or null when it never drops
 * below the floor. `subject` lets callers name the account or combined total.
 */
export function formatWarning(
  warningDate: string | null,
  floorCents: number,
  subject = "Balance",
): string | null {
  if (warningDate === null) return null;
  return `${subject} drops below ${formatCents(floorCents)} on ${formatDateShort(warningDate)}.`;
}

/** Add whole months to a date-only ISO string, clamping to the shorter month. */
export function addMonthsIso(iso: string, months: number): string {
  const parts = parseIsoParts(iso);
  if (parts === null) return iso;
  const monthIndex = parts.year * 12 + (parts.month - 1) + months;
  const year = Math.floor(monthIndex / 12);
  const month = ((monthIndex % 12) + 12) % 12;
  const lastDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const day = Math.min(parts.day, lastDay);
  return formatIsoUtc(new Date(Date.UTC(year, month, day)));
}

/** Default dashboard window: today through the same day three months later. */
export function defaultProjectionWindow(today: string): ProjectionWindow {
  return { start_date: today, end_date: addMonthsIso(today, 3) };
}

function isoToUtc(iso: string): Date | null {
  const parts = parseIsoParts(iso);
  if (parts === null) return null;
  return new Date(Date.UTC(parts.year, parts.month - 1, parts.day));
}

/**
 * Shift a window backward (-1) or forward (1) by its own inclusive length in
 * days, so consecutive windows do not overlap or leave gaps.
 */
export function shiftProjectionWindow(
  startDate: string,
  endDate: string,
  direction: -1 | 1,
): ProjectionWindow {
  const start = isoToUtc(startDate);
  const end = isoToUtc(endDate);
  if (start === null || end === null || end < start) {
    return { start_date: startDate, end_date: endDate };
  }
  const spanDays = Math.round((end.getTime() - start.getTime()) / 86_400_000) + 1;
  const shiftMs = spanDays * direction * 86_400_000;
  return {
    start_date: formatIsoUtc(new Date(start.getTime() + shiftMs)),
    end_date: formatIsoUtc(new Date(end.getTime() + shiftMs)),
  };
}
