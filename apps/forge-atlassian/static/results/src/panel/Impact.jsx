// Blast radius: what the pull request's changes reach and which checks TestNinja picked for it.
// The graph is the same one the pull request comment shows as a picture: the pull request in the
// middle, the files it changes, the areas of the app they reach, and the tests (acceptance
// criteria and suite tests) checked because of them. The rest of the team's suites stays faint.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Target } from 'lucide-react';
import { Card } from '@/components/ui/controls';
import { cn, plural } from '@/lib/utils';

const ACCENT = 'var(--tn-accent)';
const FAINT = 'var(--tn-border-strong)';

// On a narrow panel the whole picture would shrink its names to a few pixels, so it shows only
// the part the pull request reaches (the pull request, its areas, files and picked checks).
function reachedBox(nodes) {
  const hit = nodes.filter((n) => n.kind === 'pr' || n.kind === 'area' || (n.kind === 'file' && n.hit) || (n.kind === 'test' && n.picked));
  if (!hit.length) return '0 0 560 330';
  const xs = hit.map((n) => n.x);
  const ys = hit.map((n) => n.y);
  const pad = 26;
  let x0 = Math.min(...xs) - pad;
  let x1 = Math.max(...xs) + pad;
  const y0 = Math.min(...ys) - pad - 14;           // room for the area names above their circles
  const y1 = Math.max(...ys) + pad;
  if (x1 - x0 < 240) { const c = (x0 + x1) / 2; x0 = c - 120; x1 = c + 120; }
  return `${x0} ${y0} ${x1 - x0} ${y1 - y0}`;
}

export default function Impact({ impact, results = [] }) {
  const [hover, setHover] = useState(null);
  const box = useRef(null);
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(([e]) => setNarrow(e.contentRect.width < 440));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);
  const nodes = useMemo(() => Object.fromEntries((impact?.nodes || []).map((n) => [n.id, n])), [impact]);
  if (!impact?.nodes?.length) return null;
  const picked = impact.nodes.filter((n) => n.kind === 'test' && n.picked && n.suite);
  // A picked test's result: a suite test by its id, a criterion by its number (on any screen;
  // a failure on one screen counts).
  const status = (n) => {
    const mine = results.filter((r) => (n.criterion ? r.number === n.criterion && !r.testId : r.testId === n.ref));
    if (mine.some((r) => r.status === 'failed')) return 'failed';
    return mine.length && mine.every((r) => r.status === 'passed' || r.status === 'overridden') ? 'passed' : undefined;
  };
  const shown = hover && nodes[hover];
  const total = impact.pickedCount ?? impact.nodes.filter((n) => n.kind === 'test' && n.picked).length;
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-end justify-between gap-3 px-5 pb-1 pt-4">
        <div>
          <div className="flex items-center gap-1.5 text-[13px] text-muted"><Target className="size-3.5" aria-hidden="true" />Blast radius{impact.pr?.number ? ` of pull request #${impact.pr.number}` : ''}</div>
          <div className="mt-0.5 flex items-baseline gap-2">
            <span className="text-[28px] font-extrabold leading-8 tracking-[-0.02em]">{total}</span>
            <span className="text-[15px] text-fg-2">{total === 1 ? 'check' : 'checks'} picked, from {plural(impact.files || 0, 'changed file')}</span>
          </div>
        </div>
        {impact.risk && <span className="text-[13px] text-muted">Risk: <span className={cn('font-semibold', impact.risk === 'high' ? 'text-danger-text' : impact.risk === 'medium' ? 'text-warning-text' : 'text-success-text')}>{impact.risk}</span></span>}
      </div>
      {impact.summary && <p className="m-0 px-5 text-[13px] leading-5 text-fg-2">{impact.summary}</p>}
      <div ref={box} className="relative px-3">
        <svg viewBox={narrow ? reachedBox(impact.nodes) : '0 0 560 330'} className="mx-auto block h-auto w-full max-w-[600px]" role="img" aria-label="Graph of the files, areas and tests the pull request reaches">
          {impact.links.filter((lk) => !narrow || lk.hit).map((lk, i) => {
            const a = nodes[lk.from];
            const b = nodes[lk.to];
            if (!a || !b) return null;
            const on = hover && (lk.from === hover || lk.to === hover);
            return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={lk.hit ? ACCENT : FAINT} strokeWidth={on ? 2.4 : lk.hit ? 1.4 : 0.8} strokeOpacity={lk.hit ? 0.8 : 0.5} />;
          })}
          {impact.nodes.filter((n) => !narrow || n.kind === 'pr' || n.kind === 'area' || n.hit || n.picked).map((n) => {
            const common = { onMouseEnter: () => setHover(n.id), onMouseLeave: () => setHover(null), style: { cursor: 'default' } };
            if (n.kind === 'pr') {
              return (
                <g key={n.id} {...common}>
                  <circle cx={n.x} cy={n.y} r={17} fill={ACCENT} />
                  <text x={n.x} y={n.y} textAnchor="middle" dominantBaseline="central" fontSize="11" fontWeight="700" fill="var(--tn-on-accent)" pointerEvents="none">
                    {`#${impact.pr?.number ?? ''}`}
                  </text>
                </g>
              );
            }
            if (n.kind === 'area') {
              return (
                <g key={n.id} {...common}>
                  <circle cx={n.x} cy={n.y} r={11} fill="var(--tn-surface)" stroke={ACCENT} strokeWidth={2} />
                  <circle cx={n.x} cy={n.y} r={4.5} fill={ACCENT} />
                </g>
              );
            }
            if (n.kind === 'file') return <rect key={n.id} x={n.x - 3} y={n.y - 3} width={6} height={6} rx={1.5} fill={n.hit ? ACCENT : FAINT} {...common} />;
            if (n.kind === 'group') return <circle key={n.id} cx={n.x} cy={n.y} r={6.5} fill="var(--tn-surface)" stroke={FAINT} strokeWidth={1.4} {...common} />;
            const st = status(n);
            const fill = !n.picked ? FAINT : st === 'failed' ? 'var(--tn-danger)' : st === 'passed' ? 'var(--tn-success)' : ACCENT;
            return <circle key={n.id} cx={n.x} cy={n.y} r={n.picked ? 4.5 : 3} fill={fill} {...common} />;
          })}
          {/* Labels last, so no line or node covers them. */}
          {impact.nodes.filter((n) => n.kind === 'area').map((n) => (
            <text key={`label-${n.id}`} x={n.x} y={n.y - 19} textAnchor="middle" dominantBaseline="middle" fontSize="12" fontWeight="600"
              fill="var(--tn-text)" stroke="var(--tn-surface)" strokeWidth="4" strokeLinejoin="round" paintOrder="stroke" pointerEvents="none">
              {n.label}
            </text>
          ))}
        </svg>
        <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 pb-3 text-xs text-muted">
          <span className="inline-flex items-center gap-1.5"><svg width="8" height="8" aria-hidden="true"><rect width="8" height="8" rx="2" fill={ACCENT} /></svg>Changed file</span>
          <span className="inline-flex items-center gap-1.5"><svg width="8" height="8" aria-hidden="true"><circle cx="4" cy="4" r="4" fill={ACCENT} /></svg>Check picked</span>
          {results.length > 0 && <span className="inline-flex items-center gap-1.5"><svg width="8" height="8" aria-hidden="true"><circle cx="4" cy="4" r="4" fill="var(--tn-success)" /></svg>Passed</span>}
          {results.some((r) => r.status === 'failed') && <span className="inline-flex items-center gap-1.5"><svg width="8" height="8" aria-hidden="true"><circle cx="4" cy="4" r="4" fill="var(--tn-danger)" /></svg>Failed</span>}
          {!narrow && impact.nodes.some((n) => n.kind === 'group') && <span className="inline-flex items-center gap-1.5"><svg width="8" height="8" aria-hidden="true"><circle cx="4" cy="4" r="3" fill={FAINT} /></svg>Other suite tests, not picked</span>}
        </div>
        {shown && (
          <div className="pointer-events-none absolute left-1/2 top-2 max-w-[80%] -translate-x-1/2 rounded-lg bg-[#1e1f21]/90 px-2.5 py-1.5 text-xs text-white">
            {shown.kind === 'file' ? `${shown.path} (+${shown.added} −${shown.removed})`
              : shown.kind === 'area' ? `${shown.label}${shown.why ? `: ${shown.why}` : ''}`
                : shown.kind === 'test' ? `${shown.suite ? `${shown.suite} / ${shown.group}: ` : 'Criterion: '}${shown.label}${shown.why ? ` (${shown.why})` : ''}`
                  : shown.kind === 'group' ? `${shown.label}: not reached` : `Pull request #${impact.pr?.number}`}
          </div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-3">
        <span className="mr-1 text-[13px] text-muted">Areas</span>
        {(impact.areas || []).map((a) => <span key={a} className="inline-flex h-7 items-center rounded-full border border-line px-3 text-[13px] text-fg">{a}</span>)}
        {!impact.areas?.length && <span className="text-[13px] text-muted">No user-facing area</span>}
      </div>
      {picked.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1 border-t border-line px-5 py-3">
          <li className="mb-0.5 text-xs font-semibold text-muted">{plural(picked.length, 'suite test')} added to this run</li>
          {picked.map((n) => (
            <li key={n.id} className="text-[13px] leading-5 text-fg-2"><span className="font-semibold text-fg">{n.label}</span> <span className="text-muted">({n.suite} / {n.group}){n.why ? `: ${n.why}` : ''}</span></li>
          ))}
        </ul>
      )}
    </Card>
  );
}
