import { useLayoutEffect, useRef, useState } from 'react';

export interface ChartLine { value: number; tone: 'warn' | 'crit'; label: string; }

interface Props {
  points: { ts: number; v: number }[];
  windowMs: number;
  color: string;
  unit: string;
  decimals: number;
  lines: ChartLine[];          // threshold lines (always inside the y range)
  height?: number;
  label: string;               // accessible name
}

const PAD = { l: 44, r: 10, t: 8, b: 20 };

/** Simple time line (SVG): last `windowMs` up to now, threshold lines, y range fitted to data + thresholds. */
export function LineChart({ points, windowMs, color, unit, decimals, lines, height = 130, label }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(600);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.max(200, el.clientWidth)));
    ro.observe(el);
    setW(Math.max(200, el.clientWidth));
    return () => ro.disconnect();
  }, []);

  const now = points.length ? points[points.length - 1].ts : Date.now();
  const t0 = now - windowMs;
  const vals = points.map((p) => p.v).concat(lines.map((l) => l.value));
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (!Number.isFinite(lo)) { lo = 0; hi = 1; }
  const pad = Math.max((hi - lo) * 0.08, 10 ** -decimals);
  lo -= pad; hi += pad;
  const iw = w - PAD.l - PAD.r, ih = height - PAD.t - PAD.b;
  const x = (ts: number) => PAD.l + ((ts - t0) / windowMs) * iw;
  const y = (v: number) => PAD.t + (1 - (v - lo) / (hi - lo)) * ih;
  const d = points.filter((p) => p.ts >= t0).map((p, i) => `${i ? 'L' : 'M'}${x(p.ts).toFixed(1)},${y(p.v).toFixed(1)}`).join('');
  const last = points[points.length - 1];
  const ticks = [lo + pad, (lo + hi) / 2, hi - pad];

  return (
    <div className="chart" ref={box}>
      <svg width={w} height={height} role="img" aria-label={label}>
        {ticks.map((v, i) => (
          <g key={i}>
            <line x1={PAD.l} x2={w - PAD.r} y1={y(v)} y2={y(v)} className="chart-grid" />
            <text x={PAD.l - 6} y={y(v) + 4} className="chart-axis" textAnchor="end">{v.toFixed(decimals)}</text>
          </g>
        ))}
        {[30, 20, 10, 0].map((m) => (
          <text key={m} x={x(now - m * 60000)} y={height - 5} className="chart-axis" textAnchor={m === 30 ? 'start' : m === 0 ? 'end' : 'middle'}>
            {m ? `-${m} min` : 'now'}
          </text>
        ))}
        {lines.map((l) => (
          <g key={`${l.tone}${l.value}`}>
            <line x1={PAD.l} x2={w - PAD.r} y1={y(l.value)} y2={y(l.value)} className={`chart-limit chart-limit-${l.tone}`} />
            <text x={w - PAD.r - 2} y={y(l.value) - 3} className={`chart-limit-label chart-limit-label-${l.tone}`} textAnchor="end">{l.label}</text>
          </g>
        ))}
        {d && <path d={d} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" />}
        {last && <circle cx={x(last.ts)} cy={y(last.v)} r={3.5} fill={color} />}
      </svg>
      {!points.length && <div className="chart-empty muted">Waiting for readings ...</div>}
      <span className="sr-only">{last ? `${last.v.toFixed(decimals)} ${unit}` : ''}</span>
    </div>
  );
}
