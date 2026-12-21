// The last 14 days on this site, at the top of the settings page: four numbers and runs per day by
// verdict. Model cost is deliberately not shown (see services/backend overview.py).
import React, { useEffect, useState } from 'react';
import { CircleCheck, Clock3, FileText, Play } from 'lucide-react';
import { getOverview } from '../api.js';
import { clock } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Tooltip } from '@/components/ui/overlays';
import { Skeleton } from '@/components/kit';

const SERIES = [
  { key: 'allClear', label: 'All clear', color: 'var(--tn-success)' },
  { key: 'needsWork', label: 'Needs work', color: 'var(--tn-danger)' },
  { key: 'blocked', label: 'Blocked', color: 'var(--tn-warning)' },
  { key: 'other', label: 'Did not finish', color: 'var(--tn-border-strong)' },
];
const day = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });

export default function Overview({ onTrySample }) {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { getOverview().then(setData).catch(() => setFailed(true)); }, []);
  if (failed) return null;

  return (
    <section aria-label="Last 14 days" className="flex flex-col gap-2.5 rounded-[14px] border border-line px-5 pb-3 pt-3.5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <span className="text-[13px] font-semibold leading-5">Last 14 days</span>
        <span className="flex flex-wrap gap-4 text-xs leading-[18px] text-muted">
          {SERIES.slice(0, 3).map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5 whitespace-nowrap">
              <span className="size-2.5 rounded-[3px]" style={{ background: s.color }} />{s.label}
            </span>
          ))}
        </span>
      </div>
      {!data ? (
        <div className="flex items-end gap-10"><Skeleton className="h-[50px] w-[420px]" /><Skeleton className="h-11 flex-1" /></div>
      ) : data.runs === 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-3 py-1.5 text-[13px] text-fg-2">
          <span>No runs yet. They show up here as people test work items and pull requests.</span>
          <Button size="sm" onClick={onTrySample}>Try the sample project</Button>
        </div>
      ) : (
        <div className="flex flex-wrap items-end gap-x-10 gap-y-3">
          <dl className="m-0 flex flex-wrap gap-x-9 gap-y-2">
            <Figure icon={<Play />} label="Runs" value={data.runs} />
            <Figure icon={<FileText />} label="Work items tested" value={data.workItems} />
            <Figure icon={<CircleCheck />} label="Passed first time" value={data.passedFirstTime == null ? '–' : `${data.passedFirstTime}%`} />
            <Figure icon={<Clock3 />} label="Typical run" value={data.typicalSeconds == null ? '–' : clock(data.typicalSeconds)} />
          </dl>
          <Bars days={data.days} />
        </div>
      )}
    </section>
  );
}

function Figure({ icon, label, value }) {
  return (
    <div>
      <dt className="flex items-center gap-1.5 whitespace-nowrap text-xs leading-[18px] text-muted [&_svg]:size-[13px]">{icon}{label}</dt>
      <dd className="m-0 mt-0.5 whitespace-nowrap text-2xl font-bold leading-[30px] tracking-[-0.02em]">{value}</dd>
    </div>
  );
}

function Bars({ days }) {
  const max = Math.max(1, ...days.map((d) => SERIES.reduce((n, s) => n + (d[s.key] || 0), 0)));
  return (
    <div className="flex min-w-[260px] flex-1 flex-col gap-1">
      <div className="flex h-11 items-end gap-[5px]">
        {days.map((d) => {
          const total = SERIES.reduce((n, s) => n + (d[s.key] || 0), 0);
          const parts = SERIES.filter((s) => d[s.key]);
          const tip = total
            ? `${day(d.date)}: ${parts.map((s) => `${d[s.key]} ${s.label.toLowerCase()}`).join(', ')}`
            : `${day(d.date)}: no runs`;
          return (
            <Tooltip key={d.date} content={tip}>
              <span tabIndex={0} aria-label={tip} className="flex h-full flex-1 flex-col justify-end gap-0.5 rounded-sm outline-offset-1">
                {total === 0 && <i className="block h-0.5 rounded-full bg-line" />}
                {[...parts].reverse().map((s, i) => (
                  <i key={s.key} className="block min-h-[3px]"
                    style={{ height: `${(100 * d[s.key]) / max}%`, background: s.color, borderRadius: i === 0 ? '3px 3px 1px 1px' : '1px' }} />
                ))}
              </span>
            </Tooltip>
          );
        })}
      </div>
      <div className="flex justify-between text-[11px] leading-[14px] text-faint"><span>{day(days[0].date)}</span><span>Today</span></div>
    </div>
  );
}
