import type { Headroom } from "@/lib/headroom";
import { formatEuro, monthLong } from "@/lib/plan";

const tone = (cents: number) => (cents < 0 ? "var(--hot)" : "var(--ok)");

/** "Buffer in May 2027: €2,400 · lowest from then on €1,900 (June) → after this €1,000." */
export function HeadroomNote({ headroom }: { headroom: Headroom | null }) {
  if (!headroom) return null;
  if (headroom.status === "past") {
    return <p className="small mute">{monthLong(headroom.month)} is already closed or running; the plan starts later.</p>;
  }
  if (headroom.status === "beyond") {
    return <p className="small mute">{monthLong(headroom.month)} lies beyond the plan (up to {monthLong(headroom.lastMonth)}).</p>;
  }
  const h = headroom;
  return (
    <div className="headroom small" role="status" aria-live="polite">
      <div>
        Buffer in {monthLong(h.month)}: <b style={{ color: tone(h.bufferCents) }}>{formatEuro(h.bufferCents)}</b>
        {h.lowestMonth !== h.month && (
          <>
            {" "}
            · lowest from then on <b style={{ color: tone(h.lowestCents) }}>{formatEuro(h.lowestCents)}</b> ({monthLong(h.lowestMonth)})
          </>
        )}
      </div>
      {h.payer && (
        <div>
          {h.payer.name} keeps at least <b style={{ color: tone(h.payer.afterCents) }}>{formatEuro(h.payer.afterCents)}</b>
          {h.coverCents > 0 && <> · Buffer covers the missing {formatEuro(h.coverCents)}</>}
        </div>
      )}
      {h.afterCents === null ? (
        <div className="mute">This income adds to that month&apos;s savings and is split by the waterfall.</div>
      ) : (
        h.afterCents !== h.lowestCents && (
          <div>
            With this, Buffer keeps at least <b style={{ color: tone(h.afterCents) }}>{formatEuro(h.afterCents)}</b>
            {h.afterCents < 0 && " — not enough headroom"}
          </div>
        )
      )}
    </div>
  );
}
