// Small SVG charts for the quality report, the gadget and the Confluence macro.
//
// Every chart follows the same rules: thin marks (bars at most 24 px, 4 px rounded data-end,
// square at the baseline; 2 px lines), a 2 px surface gap between stacked segments, hairline
// grid in a step off the surface, text in the text colours (never the series colour), a legend
// whenever there are two series or more, and a tooltip on hover or keyboard focus for each mark.
// Colours come from the --tn-series-* and status tokens (styles.css), so dark mode follows Jira.
import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { cn } from '@/lib/utils';

// Categorical slots in their fixed order. Colour follows the entity: callers give each entity a
// slot that never changes when filters change.
export const SERIES = [1, 2, 3, 4, 5, 6, 7, 8].map((n) => `var(--tn-series-${n})`);

// The top of a count axis: the next round number above the largest value (10, 12, 16, 20, 24,
// 30, 40, 50, 60, 80, 100...), even, so the half-way gridline is a whole number too.
const niceMax = (v) => {
  if (v <= 4) return 4;
  const pow = 10 ** Math.floor(Math.log10(v));
  const top = [1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10].find((m) => m * pow >= v) * pow;
  return top % 2 ? top + 1 : top;
};
// Which axis labels to draw: every `every`-th one, and always the last, but not a regular one
// so close to the last that the two would overlap.
const showTick = (i, n, every) => i === n - 1 || (i % every === 0 && n - 1 - i >= Math.max(1, every * 0.6));
const fmt = (n) => (n == null ? '–' : n >= 10000 ? `${(n / 1000).toFixed(1)}K` : n.toLocaleString());

// The chart's own width in CSS pixels, so the SVG is drawn at 1:1 and its text stays at the
// size it says (a viewBox scaled into a narrow card shrinks every label).
function useWidth(box, fallback = 640) {
  const [w, setW] = useState(fallback);
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(([e]) => { const x = Math.round(e.contentRect.width); if (x > 40) setW(x); });
    ro.observe(box.current);
    return () => ro.disconnect();
  }, [box]);
  return w;
}

// One tooltip per chart, placed inside the chart's box.
function useTip() {
  const box = useRef(null);
  const [tip, setTip] = useState(null);
  const show = (e, content) => {
    const r = box.current?.getBoundingClientRect();
    if (!r) return;
    const t = e.currentTarget.getBoundingClientRect?.() || { left: e.clientX, top: e.clientY, width: 0 };
    setTip({ x: t.left - r.left + t.width / 2, y: t.top - r.top, w: r.width, content });
  };
  const node = tip && (
    <div role="tooltip" className="pointer-events-none absolute z-10 min-w-[140px] max-w-[260px] -translate-y-full rounded-[10px] border border-line bg-surface px-3 py-2 text-xs leading-[18px] text-fg shadow-pop"
      style={{ left: Math.min(Math.max(tip.x, 80), tip.w - 80), top: Math.max(tip.y - 8, 0), transform: 'translate(-50%, -100%)' }}>
      {tip.content}
    </div>
  );
  const width = useWidth(box);
  return { box, show, hide: () => setTip(null), node, width };
}

function TipRows({ title, rows }) {
  return (
    <>
      {title && <div className="mb-1 font-semibold text-fg">{title}</div>}
      {rows.map((r) => (
        <div key={r.label} className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-fg-2"><Swatch color={r.color} />{r.label}</span>
          <span className="font-semibold tabular-nums text-fg">{r.value}</span>
        </div>
      ))}
    </>
  );
}

export function Swatch({ color, shape = 'square', className }) {
  return <span aria-hidden="true" className={cn('inline-block size-2.5 shrink-0', shape === 'round' ? 'rounded-full' : 'rounded-[3px]', className)} style={{ background: color }} />;
}

export function Legend({ items, className }) {
  return (
    <ul className={cn('m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-xs text-fg-2', className)}>
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5">
          <Swatch color={i.color} />{i.label}{i.value != null && <span className="font-semibold tabular-nums text-fg">{fmt(i.value)}</span>}
        </li>
      ))}
    </ul>
  );
}

// A column whose top end is rounded (4 px) and whose foot is square on the baseline.
function topRounded(x, y, w, h, r = 4) {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

// Stacked columns: one per item (a run, a day), segments in the series' order, bottom first.
// bars: [{ key, label, title, values: { [series.key]: n } }], series: [{ key, label, color }]
export function StackBars({ bars, series, height = 168, label, onPick, showEvery }) {
  const { box, show, hide, node, width } = useTip();
  const pad = { l: 30, r: 8, t: 10, b: 22 };
  const totals = bars.map((b) => series.reduce((n, s) => n + (b.values[s.key] || 0), 0));
  const max = niceMax(Math.max(1, ...totals));
  const plotW = width - pad.l - pad.r;
  const plotH = height - pad.t - pad.b;
  const slot = plotW / Math.max(1, bars.length);
  const barW = Math.min(24, Math.max(4, slot * 0.58));
  const y = (v) => pad.t + plotH - (v / max) * plotH;
  const every = showEvery || Math.ceil(bars.length / Math.max(2, Math.floor(plotW / 64)));
  return (
    <div ref={box} className="relative" onMouseLeave={hide}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="block max-w-full" role="img" aria-label={label}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={pad.l} x2={width - pad.r} y1={y(max * f)} y2={y(max * f)} stroke={f === 0 ? 'var(--tn-axis)' : 'var(--tn-grid)'} strokeWidth="1" />
            <text x={pad.l - 6} y={y(max * f) + 4} textAnchor="end" className="fill-muted text-[10px]">{fmt(max * f)}</text>
          </g>
        ))}
        {bars.map((b, i) => {
          const cx = pad.l + slot * i + slot / 2;
          let acc = 0;
          const present = series.filter((s) => b.values[s.key]);
          const tipContent = <TipRows title={b.title || b.label} rows={series.map((s) => ({ label: s.label, color: s.color, value: fmt(b.values[s.key] || 0) }))} />;
          return (
            <g key={b.key || i}>
              {present.map((s, k) => {
                const v = b.values[s.key];
                const top = y(acc + v);
                const h = y(acc) - top;
                acc += v;
                // 2 px surface gap above every segment but the top one.
                const gap = k < present.length - 1 ? 2 : 0;
                const hh = Math.max(0, h - gap);
                return k === present.length - 1
                  ? <path key={s.key} d={topRounded(cx - barW / 2, top, barW, hh)} fill={s.color} />
                  : <rect key={s.key} x={cx - barW / 2} y={top + gap} width={barW} height={hh} fill={s.color} />;
              })}
              <rect x={cx - slot / 2} y={pad.t} width={slot} height={plotH} fill="transparent" tabIndex={0}
                className={cn('outline-none', onPick && 'cursor-pointer')} aria-label={`${b.title || b.label}: ${series.map((s) => `${b.values[s.key] || 0} ${s.label.toLowerCase()}`).join(', ')}`}
                onMouseEnter={(e) => show(e, tipContent)} onFocus={(e) => show(e, tipContent)} onBlur={hide}
                onClick={() => onPick?.(b)} />
              {showTick(i, bars.length, every) && (
                <text x={cx} y={height - 6} textAnchor="middle" className="fill-muted text-[10px]">{b.label}</text>
              )}
            </g>
          );
        })}
      </svg>
      {node}
    </div>
  );
}

// A line over time with a faint wash under it, a crosshair and a tooltip; values may be null
// (no runs that day), which breaks the line. unit: '%' fixes the scale at 0-100.
export function TrendLine({ points, height = 168, label, unit = '', color = 'var(--tn-series-1)', name = 'Value' }) {
  const { box, show, hide, node, width } = useTip();
  const id = useId();
  const [hover, setHover] = useState(null);
  const pad = { l: 34, r: 14, t: 12, b: 22 };
  const vals = points.map((p) => p.value).filter((v) => v != null);
  const max = unit === '%' ? 100 : niceMax(Math.max(1, ...vals));
  const plotW = width - pad.l - pad.r;
  const plotH = height - pad.t - pad.b;
  const x = (i) => pad.l + (points.length < 2 ? plotW / 2 : (plotW * i) / (points.length - 1));
  const y = (v) => pad.t + plotH - (v / max) * plotH;
  const segments = useMemo(() => {
    const out = [];
    let cur = [];
    points.forEach((p, i) => {
      if (p.value == null) { if (cur.length) out.push(cur); cur = []; } else cur.push([x(i), y(p.value)]);
    });
    if (cur.length) out.push(cur);
    return out;
  }, [points, width]); // eslint-disable-line react-hooks/exhaustive-deps
  const lastIdx = points.map((p) => p.value).lastIndexOf(points.filter((p) => p.value != null).slice(-1)[0]?.value);
  const every = Math.ceil(points.length / Math.max(2, Math.floor(plotW / 70)));
  const onMove = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const fx = ((e.clientX - r.left) / r.width) * width;
    const i = Math.max(0, Math.min(points.length - 1, Math.round(((fx - pad.l) / plotW) * (points.length - 1))));
    setHover(i);
    const p = points[i];
    show({ currentTarget: { getBoundingClientRect: () => ({ left: r.left + (x(i) / width) * r.width, top: r.top + ((p.value != null ? y(p.value) : pad.t) / height) * r.height, width: 0 }) } },
      <TipRows title={p.title || p.label} rows={[{ label: name, color, value: p.value == null ? 'No runs' : `${fmt(p.value)}${unit}` }]} />);
  };
  return (
    <div ref={box} className="relative" onMouseLeave={() => { hide(); setHover(null); }}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="block max-w-full" role="img" aria-label={label} onMouseMove={onMove}>
        <defs>
          <linearGradient id={`${id}-wash`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor={color} stopOpacity="0.12" />
            <stop offset="1" stopColor={color} stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={pad.l} x2={width - pad.r} y1={y(max * f)} y2={y(max * f)} stroke={f === 0 ? 'var(--tn-axis)' : 'var(--tn-grid)'} strokeWidth="1" />
            <text x={pad.l - 6} y={y(max * f) + 4} textAnchor="end" className="fill-muted text-[10px]">{fmt(max * f)}{unit}</text>
          </g>
        ))}
        {segments.map((seg, k) => (
          <g key={k}>
            {seg.length > 1 && segments.length === 1 && <path d={`M${seg[0][0]},${y(0)}L${seg.map((p) => p.join(',')).join('L')}L${seg[seg.length - 1][0]},${y(0)}Z`} fill={`url(#${id}-wash)`} />}
            {seg.length > 1
              ? <polyline points={seg.map((p) => p.join(',')).join(' ')} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
              : <circle cx={seg[0][0]} cy={seg[0][1]} r="3.5" fill={color} />}
          </g>
        ))}
        {hover != null && <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={pad.t + plotH} stroke="var(--tn-axis)" strokeWidth="1" />}
        {hover != null && points[hover]?.value != null && <circle cx={x(hover)} cy={y(points[hover].value)} r="5" fill={color} stroke="var(--tn-surface)" strokeWidth="2" />}
        {lastIdx >= 0 && hover == null && (
          <>
            <circle cx={x(lastIdx)} cy={y(points[lastIdx].value)} r="4.5" fill={color} stroke="var(--tn-surface)" strokeWidth="2" />
            <text x={Math.min(x(lastIdx), width - pad.r - 2)} y={y(points[lastIdx].value) - 10} textAnchor="end" className="fill-fg text-[11px] font-semibold">{fmt(points[lastIdx].value)}{unit}</text>
          </>
        )}
        {points.map((p, i) => (showTick(i, points.length, every) ? (
          <text key={i} x={x(i)} y={height - 6} textAnchor={i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle'} className="fill-muted text-[10px]">{p.label}</text>
        ) : null))}
      </svg>
      {node}
    </div>
  );
}

// A tiny trend for a stat tile: history in the secondary ink, the latest point in the accent.
// Only days with data count (a day without runs is a gap, not a zero), they are spaced evenly,
// and it needs three of them to say anything: two points are a tick, not a trend. `domain`
// fixes the scale (a pass rate is 0 to 100, so 100 to 63 is a drop, not a cliff); counts start
// at zero.
export function Sparkline({ values, height = 30, width = 96, color = 'var(--tn-text-2)', domain, className }) {
  const known = values.map((v) => (v == null || Number.isNaN(Number(v)) ? null : Number(v))).filter((v) => v != null);
  if (known.length < 3) return null;
  const lo = domain ? domain[0] : Math.min(0, ...known);
  const hi = domain ? domain[1] : Math.max(...known, lo + 1) * 1.08;
  const span = hi - lo || 1;
  const pad = 5;
  const x = (i) => pad + ((width - pad * 2) * i) / (known.length - 1);
  const y = (v) => height - pad - ((Math.min(hi, Math.max(lo, v)) - lo) / span) * (height - pad * 2);
  const pts = known.map((v, i) => [x(i), y(v)]);
  const last = pts[pts.length - 1];
  // A smooth line through the points (Catmull-Rom as Bézier curves).
  const d = pts.map((pt, i) => {
    if (i === 0) return `M${pt[0]},${pt[1]}`;
    const p0 = pts[i - 2] || pts[i - 1];
    const p1 = pts[i - 1];
    const p2 = pt;
    const p3 = pts[i + 1] || pt;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    return `C${c1[0]},${c1[1]} ${c2[0]},${c2[1]} ${p2[0]},${p2[1]}`;
  }).join(' ');
  return (
    // Fluid: as wide as `width` at most, narrower when the card is (it scales down evenly).
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="xMaxYMax meet" style={{ width: '100%', maxWidth: width, height: 'auto' }}
      className={cn('block min-w-0', className)} aria-hidden="true">
      <path d={d} fill="none" stroke={color} strokeOpacity="0.6" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={last[0]} cy={last[1]} r="3" fill="var(--tn-accent)" stroke="var(--tn-surface)" strokeWidth="1.5" />
    </svg>
  );
}

// Parts of one whole around a ring, 2 px gaps between them, the total in the middle, and the
// parts listed under it with their counts (the list is the legend and the labels).
export function Donut({ parts, total, totalLabel, label, size = 132 }) {
  const { box, show, hide, node } = useTip();
  const shown = parts.filter((p) => p.value > 0);
  const sum = shown.reduce((n, p) => n + p.value, 0);
  const stroke = 14;
  const r = size / 2 - stroke / 2 - 2;
  const c = 2 * Math.PI * r;
  const gap = shown.length > 1 ? 2.5 : 0;
  let acc = 0;
  return (
    <div ref={box} className="relative flex flex-col items-center gap-3" onMouseLeave={hide}>
      <div className="relative" style={{ width: size, height: size }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label}>
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--tn-muted-bg)" strokeWidth={stroke} />
          <g transform={`rotate(-90 ${size / 2} ${size / 2})`}>
            {shown.map((p) => {
              const len = (p.value / (sum || 1)) * c;
              const dash = Math.max(0.5, len - gap);
              const el = (
                <circle key={p.label} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={p.color} strokeWidth={stroke}
                  strokeDasharray={`${dash} ${c - dash}`} strokeDashoffset={-acc - gap / 2} tabIndex={0} className="cursor-default outline-none"
                  style={{ pointerEvents: 'stroke' }} aria-label={`${p.label}: ${p.value}`}
                  onMouseEnter={(e) => show(e, <TipRows rows={[{ label: p.label, color: p.color, value: `${p.value} (${Math.round((100 * p.value) / (sum || 1))}%)` }]} />)}
                  onFocus={(e) => show(e, <TipRows rows={[{ label: p.label, color: p.color, value: `${p.value}` }]} />)} onBlur={hide} />
              );
              acc += len;
              return el;
            })}
          </g>
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-[22px] font-bold leading-7 tabular-nums text-fg">{fmt(total ?? sum)}</span>
          {totalLabel && <span className="text-[11px] leading-[14px] text-muted">{totalLabel}</span>}
        </div>
      </div>
      <ul className="m-0 flex w-full list-none flex-col gap-1.5 p-0">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center justify-between gap-3 text-[13px]">
            <span className="flex min-w-0 items-center gap-2 text-fg-2"><Swatch color={p.color} /><span className="truncate">{p.label}</span></span>
            <span className="font-semibold tabular-nums text-fg">{fmt(p.value)}</span>
          </li>
        ))}
      </ul>
      {node}
    </div>
  );
}

// Results of one check over its recent runs, oldest first: thin bars coloured by result.
const RESULT_FILL = { passed: 'var(--tn-success)', overridden: 'var(--tn-discovery)', failed: 'var(--tn-danger)', could_not_verify: 'var(--tn-warning)' };
const RESULT_WORD = { passed: 'Passed', overridden: 'Accepted', failed: 'Failed', could_not_verify: 'Could not verify' };
export function ResultStrip({ results, current = true, className }) {
  return (
    <span className={cn('inline-flex h-4 items-end gap-[3px]', className)} role="img"
      aria-label={`Results, oldest first: ${results.map((r) => RESULT_WORD[r] || r).join(', ')}`}>
      {results.map((r, i) => (
        <i key={i} title={RESULT_WORD[r] || r} className={cn('w-[5px] rounded-[2px]', current && i === results.length - 1 ? 'h-4' : 'h-3')}
          style={{ background: RESULT_FILL[r] || 'var(--tn-border-strong)' }} />
      ))}
    </span>
  );
}
