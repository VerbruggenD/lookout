"use client";

import { useEffect, useRef, useState } from "react";
import type { Envelope, ProjectionMonth } from "@/lib/api";
import { LockIcon } from "@/components/bits";
import {
  formatEuro,
  formatSigned,
  monthDetail,
  nearestIndex,
  pointShort,
  niceMax,
  ruleLabel,
  spreadLabels,
  stackBands,
} from "@/lib/plan";

/** Envelopes in chart order: locked first, then by priority, buffer last. */
export function chartOrder(envelopes: Envelope[]): Envelope[] {
  const rank = (e: Envelope) => (e.locked ? 0 : e.kind === "buffer" ? 2 : 1);
  return [...envelopes].sort((a, b) => rank(a) - rank(b) || a.priority - b.priority || a.id - b.id);
}

function useWidth<T extends Element>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(800);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width || 800));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Stacked envelope balances: closed months (dots) and plan, one colour per envelope. */
export function StackChart({ months, envelopes }: { months: ProjectionMonth[]; envelopes: Envelope[] }) {
  const [ref, width] = useWidth<SVGSVGElement>();
  const [hover, setHover] = useState<number | null>(null);
  const ordered = chartOrder(envelopes);
  const H = 320;
  const narrow = width < 560;
  const pl = 12, pr = narrow ? 100 : 150, pt = 20, pb = 30;
  const iw = Math.max(10, width - pl - pr), ih = H - pt - pb;
  const bands = stackBands(months, ordered.map((e) => e.id));
  const totals = months.map((_, i) => bands.at(-1)?.upper[i] ?? 0);
  const max = niceMax(Math.max(0, ...totals));
  const x = (i: number) => pl + (months.length > 1 ? (i / (months.length - 1)) * iw : iw / 2);
  const y = (v: number) => pt + ih - (v / max) * ih;
  const closed = months.filter((m) => m.actual).length;
  const labelY = spreadLabels(
    bands.map((b) => y((b.upper.at(-1)! + b.lower.at(-1)!) / 2)),
    15,
  );
  const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => f * max);
  const detail = hover === null ? null : monthDetail(months, hover, ordered);

  function pointAt(clientX: number, target: SVGSVGElement) {
    const left = target.getBoundingClientRect().left;
    const index = nearestIndex(clientX - left, pl, iw, months.length);
    if (index !== null) setHover(index);
  }

  function onKey(event: React.KeyboardEvent) {
    if (!months.length) return;
    const current = hover ?? closed;
    if (event.key === "ArrowRight") setHover(Math.min(months.length - 1, current + 1));
    else if (event.key === "ArrowLeft") setHover(Math.max(0, current - 1));
    else if (event.key === "Escape") setHover(null);
    else return;
    event.preventDefault();
  }

  return (
    <div className="chart-wrap">
    <svg
      ref={ref}
      className="chart"
      role="img"
      aria-label="Envelope balances per month, stacked. Use the arrow keys to read a month."
      tabIndex={0}
      onPointerMove={(e) => pointAt(e.clientX, e.currentTarget)}
      onPointerDown={(e) => pointAt(e.clientX, e.currentTarget)}
      onPointerLeave={() => setHover(null)}
      onKeyDown={onKey}
      onBlur={() => setHover(null)}
    >
      {closed > 0 && (
        <rect x={pl} y={pt} width={x(closed - 1) - pl + (x(1) - x(0)) / 2} height={ih} fill="var(--ink)" opacity={0.05} />
      )}
      {grid.map((g) => (
        <g key={g}>
          <line x1={pl} x2={pl + iw} y1={y(g)} y2={y(g)} stroke="var(--line)" />
          {g > 0 && (
            <text x={pl + 4} y={y(g) - 4} fontSize={12} fill="var(--mute)">
              {formatEuro(g)}
            </text>
          )}
        </g>
      ))}
      {bands.map((band, b) => {
        const top = band.upper.map((v, i) => `${x(i)},${y(v)}`);
        const bottom = band.lower.map((v, i) => `${x(i)},${y(v)}`).reverse();
        return <polygon key={band.envelopeId} points={[...top, ...bottom].join(" ")} fill={ordered[b].color} opacity={0.88} />;
      })}
      <polyline points={totals.map((v, i) => `${x(i)},${y(v)}`).join(" ")} fill="none" stroke="var(--ink)" strokeWidth={2} />
      {months.map((m, i) =>
        m.actual ? <circle key={m.month} cx={x(i)} cy={y(totals[i])} r={5} fill="var(--bg)" stroke="var(--ink)" strokeWidth={2.5} /> : null,
      )}
      {closed > 0 && (
        <text x={pl + 6} y={pt + 14} fontSize={12} fontWeight={600} fill="var(--ink)">
          closed
        </text>
      )}
      <text x={x(closed) + 6} y={pt + 14} fontSize={12} fontWeight={600} fill="var(--ink)">
        plan →
      </text>
      {bands.map((band, b) => (
        <g key={band.envelopeId}>
          <rect x={pl + iw + 8} y={labelY[b] - 5} width={10} height={10} rx={2} fill={ordered[b].color} />
          <text x={pl + iw + 22} y={labelY[b] + 4} fontSize={12} fill={band.last < 0 ? "var(--hot)" : "var(--ink)"}>
            {ordered[b].name}
            {narrow ? "" : ` ${formatEuro(band.last)}`}
          </text>
        </g>
      ))}
      {months.map((m, i) =>
        !narrow || i % 2 === 0 ? (
          <text key={m.month} x={x(i)} y={H - 10} fontSize={12} textAnchor="middle" fill="var(--mute)">
            {pointShort(m)}
          </text>
        ) : null,
      )}
      {hover !== null && (
        <g pointerEvents="none">
          <line x1={x(hover)} x2={x(hover)} y1={pt} y2={pt + ih} stroke="var(--ink)" strokeWidth={1.5} strokeDasharray="4 3" />
          {bands.map((band, b) =>
            band.upper[hover] > band.lower[hover] ? (
              <circle key={band.envelopeId} cx={x(hover)} cy={y(band.upper[hover])} r={4} fill={ordered[b].color} stroke="var(--panel)" strokeWidth={1.5} />
            ) : null,
          )}
        </g>
      )}
    </svg>
    {detail && hover !== null && (
      <div
        className="chart-tip"
        role="status"
        style={x(hover) > width / 2 ? { right: width - x(hover) + 12 } : { left: x(hover) + 12 }}
      >
        <div className="tip-head">
          <b>{detail.label}</b> <span className="mute">{detail.now ? "today" : detail.actual ? "closed" : "plan"}</span>
        </div>
        {detail.rows.map((r) => (
          <div className="tip-row" key={r.envelopeId}>
            <span className="dot" style={{ background: r.color }} />
            <span>{r.name}</span>
            <span className="num" style={{ color: r.balanceCents < 0 ? "var(--hot)" : undefined }}>{formatEuro(r.balanceCents)}</span>
            <span className="num mute">{r.changeCents ? formatSigned(r.changeCents) : ""}</span>
          </div>
        ))}
        <div className="tip-row tip-total">
          <span />
          <span>Total</span>
          <span className="num">{formatEuro(detail.totalCents)}</span>
          <span />
        </div>
      </div>
    )}
    </div>
  );
}

/** One month's savings as a coloured bar, one segment per envelope. */
export function MonthBar({ month, envelopes }: { month: ProjectionMonth; envelopes: Envelope[] }) {
  const parts = chartOrder(envelopes)
    .map((e) => ({ e, amount: month.items.find((i) => i.envelope_id === e.id)?.allocated_cents ?? 0 }))
    .filter((p) => p.amount > 0);
  if (parts.length === 0) return <div className="seg" />;
  return (
    <div className="seg">
      {parts.map(({ e, amount }) => (
        <div key={e.id} style={{ flex: amount, background: e.color }} title={`${e.name} ${formatEuro(amount)}`}>
          {e.name} {formatEuro(amount)}
        </div>
      ))}
    </div>
  );
}

/** The waterfall of one planned month: locked first, free savings, flexible, remainder, buffer. */
export function Waterfall({ month, envelopes }: { month: ProjectionMonth; envelopes: Envelope[] }) {
  const total = Math.max(1, month.savings_cents);
  const allocated = (e: Envelope) => month.items.find((i) => i.envelope_id === e.id)?.allocated_cents ?? 0;
  const byPriority = [...envelopes].sort((a, b) => a.priority - b.priority || a.id - b.id);
  const stage = (e: Envelope) =>
    e.locked ? 0 : e.kind === "buffer" ? 3 : e.rule_mode === "remainder" ? 2 : 1;
  const ordered = [...byPriority].sort((a, b) => stage(a) - stage(b));
  let left = month.savings_cents;
  const rows: React.ReactNode[] = [];
  let freeShown = false;
  for (const e of ordered) {
    if (!freeShown && stage(e) > 0) {
      freeShown = true;
      rows.push(
        <div className="wr" key="free">
          <div>
            <b>Free savings</b>
            <small>after locked envelopes</small>
          </div>
          <div className="track">
            <div className="take" style={{ left: 0, width: `${(month.free_cents / total) * 100}%`, background: "var(--ink)", color: "var(--bg)" }}>
              base for every %
            </div>
          </div>
          <div className="num">{formatEuro(month.free_cents)}</div>
        </div>,
      );
    }
    const give = allocated(e);
    rows.push(
      <div className="wr" key={e.id}>
        <div>
          {e.name}
          {e.locked && <LockIcon />}
          <small>{ruleLabel(e)}</small>
        </div>
        <div className="track">
          <div className="left" style={{ width: `${(Math.max(0, left) / total) * 100}%` }} />
          <div className="take" style={{ left: `${(Math.max(0, left - give) / total) * 100}%`, width: `${(give / total) * 100}%`, background: e.color }} />
        </div>
        <div className="num">{formatEuro(give)}</div>
      </div>,
    );
    left -= give;
  }
  return <div className="wf">{rows}</div>;
}
