import { useEffect, useRef, useState } from "react";
import type { Bucket, Period } from "../core/protocol";
import { formatSeconds, formatTokens } from "../core/runs";
import { formatCost, type Metric, ticks } from "../core/usage";

const HEIGHT = 208;
const TOP = 10;
const BASE = HEIGHT - 24;
const LEFT = 48;

const FORMAT: Record<Metric, (n: number) => string> = {
  tokens: formatTokens,
  seconds: formatSeconds,
  cost_usd: formatCost,
};

/** A column with a rounded top; the bottom sits square on the baseline or the segment below. */
const column = (x: number, y: number, w: number, h: number, round: boolean) => {
  const r = round ? Math.min(4, h, w / 2) : 0;
  return `M${x},${y + h}V${y + r}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}V${y + h}z`;
};

/** Tokens, time, or cost per period. Tokens split into the agent's and JAMNIK's own. */
export function UsageChart({
  periods,
  metric,
  bucket,
}: {
  periods: Period[];
  metric: Metric;
  bucket: Bucket;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);

  const value = (p: Period) => p.totals[metric] ?? 0;
  const scale = ticks(Math.max(...periods.map(value)));
  const top = scale.at(-1)!;
  const y = (n: number) => BASE - (n / top) * (BASE - TOP);
  const band = (width - LEFT) / periods.length;
  const bar = Math.max(2, Math.min(24, band * 0.7));
  // Dates that fit; the last period always has one.
  const every = Math.ceil(periods.length / Math.max(1, Math.floor((width - LEFT) / 62)));
  const format = FORMAT[metric];
  const shown = at === null ? null : periods[at];
  // Next to the column, on the side with room, so it does not cover what it describes.
  const right = LEFT + band * (at ?? 0) + (band + bar) / 2 + 8;
  const beside = right + 176 <= width ? right : Math.max(0, right - bar - 16 - 176);

  return (
    <div ref={box} className="relative">
      <svg
        width={width}
        height={HEIGHT}
        role="group"
        aria-label={`${metric === "tokens" ? "Tokens" : metric === "seconds" ? "Model time" : "Estimated cost"} per ${bucket}`}
        className="block"
        onPointerLeave={() => setAt(null)}
      >
        {scale.map((t) => (
          <g key={t}>
            <line x1={LEFT} x2={width} y1={y(t)} y2={y(t)} className="stroke-line" />
            <text x={LEFT - 8} y={y(t) + 3.5} textAnchor="end" className="fill-faint text-[10.5px] tabular-nums">
              {t === 0 ? "0" : format(t).replace(/\.0+(?=\D|$)/, "").replace(/ 0[sm]$/, "")}
            </text>
          </g>
        ))}
        {periods.map((p, i) => {
          const x = LEFT + band * i + (band - bar) / 2;
          const own = metric === "tokens" ? p.own_tokens : 0;
          const rest = value(p) - own;
          const split = y(rest) - (own && rest ? 2 : 0);
          const ownHeight = own ? Math.max(1, split - y(value(p))) : 0;
          return (
            <g
              key={p.start}
              tabIndex={0}
              role="img"
              aria-label={`${p.label}: ${format(value(p))}`}
              className="outline-none [&:focus-visible>rect]:fill-sunken"
              onPointerEnter={() => setAt(i)}
              onFocus={() => setAt(i)}
              onBlur={() => setAt(null)}
              opacity={at === null || at === i ? 1 : 0.45}
            >
              <rect x={LEFT + band * i} y={TOP} width={band} height={BASE - TOP} fill="transparent" />
              {rest > 0 && (
                <path d={column(x, y(rest), bar, BASE - y(rest), !own)} fill="var(--series-agent)" />
              )}
              {own > 0 && (
                <path d={column(x, split - ownHeight, bar, ownHeight, true)} fill="var(--series-own)" />
              )}
              {(periods.length - 1 - i) % every === 0 && (
                <text
                  x={Math.min(x + bar / 2, width - 18)}
                  y={HEIGHT - 6}
                  textAnchor="middle"
                  className="fill-faint text-[10.5px]"
                >
                  {p.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      {shown && at !== null && (
        <div
          className="pointer-events-none absolute top-0 z-10 w-44 rounded-[8px] border border-line bg-raised px-3 py-2 text-[12px] shadow-pop"
          style={{ left: beside }}
        >
          <div className="text-faint">{bucket === "week" ? `Week of ${shown.label}` : shown.label}</div>
          {metric === "tokens" ? (
            <>
              <Reading color="var(--series-agent)" name="Agent" value={format(value(shown) - shown.own_tokens)} />
              <Reading color="var(--series-own)" name="JAMNIK" value={format(shown.own_tokens)} />
            </>
          ) : (
            <Reading
              color="var(--series-agent)"
              name={metric === "seconds" ? "Model time" : "Estimated"}
              value={shown.totals[metric] === null ? "not reported" : format(value(shown))}
            />
          )}
          <div className="mt-1 text-faint">
            {shown.totals.calls === 1 ? "1 call" : `${shown.totals.calls} calls`}
          </div>
        </div>
      )}
    </div>
  );
}

function Reading({ color, name, value }: { color: string; name: string; value: string }) {
  return (
    <div className="mt-1 flex items-center gap-2">
      <span className="h-[2px] w-3 rounded" style={{ background: color }} />
      <span className="font-semibold tabular-nums">{value}</span>
      <span className="text-muted">{name}</span>
    </div>
  );
}
