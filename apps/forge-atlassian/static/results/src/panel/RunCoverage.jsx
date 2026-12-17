// Coverage of one run, under its results (coverage.py's run_view): the screens the tester
// reached, how much of what can be done there it tried, and the screens the pull request's
// changes reach (from the blast radius) that the run never opened. The same line goes in the
// pull request comment; the whole app's map is on the TestNinja page.
import React, { useState } from 'react';
import { AlertTriangle, ChevronDown, CircleDashed, Compass, ExternalLink } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/controls';
import { cn, openLink, plural } from '@/lib/utils';
import { clause } from '../jira/Coverage.jsx';

const toneOf = (pct) => (pct == null ? 'none' : pct < 50 ? 'danger' : pct < 80 ? 'warning' : 'success');
const BAR = { danger: 'var(--tn-danger)', warning: 'var(--tn-warning)', success: 'var(--tn-success)', none: 'var(--tn-border-strong)' };
const TEXT = { danger: 'text-danger-text', warning: 'text-warning-text', success: 'text-success-text', none: 'text-muted' };

export default function RunCoverage({ coverage: c }) {
  const [open, setOpen] = useState(null);
  if (!c?.screens?.length) return null;
  const n = c.screens.length;
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-end justify-between gap-3 px-5 pb-1 pt-4">
        <div>
          <div className="flex items-center gap-1.5 text-[13px] text-muted"><Compass className="size-3.5" aria-hidden="true" />Coverage of this run</div>
          <div className="mt-0.5 flex items-baseline gap-2">
            <span className={cn('text-[28px] font-extrabold leading-8 tracking-[-0.02em] tabular-nums', TEXT[toneOf(c.pct)])}>{c.pct == null ? '–' : `${c.pct}%`}</span>
            <span className="text-[15px] text-fg-2">of what can be done on the {plural(n, 'screen')} it reached</span>
          </div>
        </div>
        {c.mapUrl && <Button variant="link" size="sm" onClick={(e) => openLink(e, c.mapUrl)}>Open the coverage map<ExternalLink aria-hidden="true" /></Button>}
      </div>
      {c.notReached?.length > 0 && (
        <div className="mx-5 mt-3 flex gap-2.5 rounded-[12px] border border-line px-3.5 py-2.5">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning-text" aria-hidden="true" />
          <div className="min-w-0 text-[13px] leading-5">
            <span className="font-semibold text-fg">Not opened, though this change reaches {c.notReached.length === 1 ? 'it' : 'them'}</span>
            <ul className="m-0 mt-1 flex list-none flex-col gap-0.5 p-0">
              {c.notReached.map((m) => (
                <li key={m.path} className="flex flex-wrap items-baseline gap-x-2 text-fg-2">
                  <code className="font-mono text-[12.5px] font-semibold text-fg">{m.path}</code>
                  <span className="text-muted">{[m.title, m.area && `area ${m.area}`].filter(Boolean).join(', ')}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      <ul className="m-0 mt-2 flex list-none flex-col p-0 pb-2">
        {c.screens.map((s) => {
          const tone = toneOf(s.pct);
          const isOpen = open === s.path;
          const gaps = s.missing || [];
          return (
            <li key={s.path} className="border-0 border-t border-solid border-line first:border-t-0">
              <button type="button" onClick={() => setOpen(isOpen ? null : s.path)} disabled={!gaps.length} aria-expanded={gaps.length ? isOpen : undefined}
                className="flex w-full items-center gap-3 border-0 bg-transparent px-5 py-2.5 text-left enabled:hover:bg-muted-bg disabled:cursor-default">
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-mono text-[12.5px] font-semibold text-fg">{s.path}</span>
                  <span className="block truncate text-xs text-muted">{s.title || 'Untitled screen'}{s.checks ? `, ${plural(s.checks, 'check')} judged here` : ', nothing checked here'}</span>
                </span>
                <span className="hidden w-24 shrink-0 @md:block" aria-hidden="true">
                  <span className="block h-1 overflow-hidden rounded-full bg-muted-bg"><span className="block h-full rounded-full" style={{ width: `${Math.max(s.pct || 0, s.pct ? 3 : 0)}%`, background: BAR[tone] }} /></span>
                </span>
                <span className={cn('w-10 shrink-0 text-right text-[13px] font-bold tabular-nums', TEXT[tone])}>{s.pct == null ? '–' : `${s.pct}%`}</span>
                <ChevronDown className={cn('size-3.5 shrink-0 text-faint transition-transform duration-150', isOpen && 'rotate-180', !gaps.length && 'invisible')} aria-hidden="true" />
              </button>
              {isOpen && (
                <ul className="m-0 flex list-none flex-col gap-1.5 px-5 pb-3 pt-0">
                  {gaps.map((g) => (
                    <li key={`${g.role}${g.name}`} className="flex items-start gap-2 text-xs leading-[18px] text-fg-2">
                      <CircleDashed className="mt-px size-3.5 shrink-0 text-danger-text" aria-hidden="true" />
                      <span><span className="font-medium text-fg">{g.name.replace(/ …$/, '')}</span>{g.name.endsWith(' …') && <span className="text-muted"> (each row)</span>}: {clause(g.missing)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
