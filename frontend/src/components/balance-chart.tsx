import type { ProjectionPoint } from "@/lib/api";
import { computeChartGeometry, formatDateShort } from "@/lib/chart";
import { formatCents } from "@/lib/money";

const DEFAULT_WIDTH = 720;
const DEFAULT_HEIGHT = 260;
const DEFAULT_PADDING = 72;

export type BalanceChartProps = {
  points: ProjectionPoint[];
  title: string;
  floorCents?: number;
  width?: number;
  height?: number;
  ariaLabel?: string;
};

/**
 * Presentational SVG line chart for a projected balance series. Geometry is
 * computed by `computeChartGeometry`; no charting library is involved.
 */
export function BalanceChart({
  points,
  title,
  floorCents,
  width = DEFAULT_WIDTH,
  height = DEFAULT_HEIGHT,
  ariaLabel,
}: BalanceChartProps) {
  const padding = DEFAULT_PADDING;
  const geometry = computeChartGeometry(points, width, height, padding);
  const plotHeight = height - padding * 2;
  const baselineY = height - padding;

  let floorY: number | null = null;
  if (
    geometry !== null &&
    floorCents !== undefined &&
    floorCents >= geometry.min &&
    floorCents <= geometry.max
  ) {
    floorY =
      geometry.max === geometry.min
        ? padding + plotHeight / 2
        : padding + ((geometry.max - floorCents) / (geometry.max - geometry.min)) * plotHeight;
  }

  const firstDate = points.length > 0 ? points[0].date : null;
  const lastDate = points.length > 0 ? points[points.length - 1].date : null;

  return (
    <section>
      <h2 className="text-sm font-medium text-slate-700">{title}</h2>
      {geometry === null ? (
        <p className="mt-2 rounded-lg border border-dashed border-slate-200 p-6 text-sm text-slate-500">
          No projection data in this window yet.
        </p>
      ) : (
        <svg
          role="img"
          aria-label={ariaLabel ?? `${title} projection chart`}
          viewBox={`0 0 ${width} ${height}`}
          className="mt-2 h-auto w-full"
        >
          {geometry.ticks.map((tick) => (
            <g key={`${tick.y}-${tick.label}`}>
              <line
                x1={padding}
                x2={width - padding}
                y1={tick.y}
                y2={tick.y}
                className="stroke-slate-100"
                strokeWidth={1}
              />
              <text
                x={padding - 8}
                y={tick.y + 3}
                textAnchor="end"
                fontSize={10}
                className="fill-slate-500"
              >
                {tick.label}
              </text>
            </g>
          ))}

          <line
            x1={padding}
            x2={width - padding}
            y1={baselineY}
            y2={baselineY}
            className="stroke-slate-300"
            strokeWidth={1}
          />

          {floorY !== null && floorCents !== undefined ? (
            <g>
              <line
                x1={padding}
                x2={width - padding}
                y1={floorY}
                y2={floorY}
                className="stroke-amber-500"
                strokeWidth={1}
                strokeDasharray="4 4"
              />
              <text
                x={width - padding}
                y={floorY - 4}
                textAnchor="end"
                fontSize={10}
                className="fill-amber-600"
              >
                Floor {formatCents(floorCents)}
              </text>
            </g>
          ) : null}

          {geometry.areaPath ? (
            <path d={geometry.areaPath} className="fill-slate-100" stroke="none" />
          ) : null}

          <path
            d={geometry.path}
            fill="none"
            className="stroke-slate-800"
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />

          {geometry.coords.map((coord) => (
            <circle
              key={`${coord.date}-${coord.x}`}
              cx={coord.x}
              cy={coord.y}
              r={2.5}
              className="fill-white stroke-slate-800"
              strokeWidth={1.5}
            >
              <title>{`${coord.date} · ${formatCents(coord.balance_cents)}`}</title>
            </circle>
          ))}

          {firstDate && lastDate ? (
            <>
              <text
                x={padding}
                y={height - 12}
                fontSize={10}
                className="fill-slate-500"
              >
                {formatDateShort(firstDate)}
              </text>
              <text
                x={width - padding}
                y={height - 12}
                textAnchor="end"
                fontSize={10}
                className="fill-slate-500"
              >
                {formatDateShort(lastDate)}
              </text>
            </>
          ) : null}
        </svg>
      )}
    </section>
  );
}
