/* A small bar chart over time buckets.
 *
 * Bars, not a line. There are usually a handful of points; a line through five
 * implies a continuity the data does not have, and bars read correctly when a day
 * is missing instead of interpolating across the gap.
 *
 * Shared by the outcome drill-down and capture health rather than copied — two
 * copies of a chart is two places for the axis convention to drift. */

export interface TrendBar {
  readonly bucket: string;
  readonly value: number;
  readonly tip: string;
}

export function Trend({ bars }: { readonly bars: readonly TrendBar[] }): React.ReactElement {
  const peak = Math.max(...bars.map((b) => b.value), 0);
  return (
    <div className="trend">
      {bars.map((bar) => (
        <div className="trend-col" key={bar.bucket}>
          <div
            className="trend-bar tip"
            /* A 2% floor so a real but tiny value is a visible mark rather than an
             * empty slot, which reads as "no data". */
            style={{ height: `${peak > 0 ? Math.max((bar.value / peak) * 100, 2) : 0}%` }}
            data-tip={bar.tip}
          />
          <span className="trend-label m">{bar.bucket.slice(5)}</span>
        </div>
      ))}
    </div>
  );
}
