// Small pieces shared by TestNinja's views outside the work item: gadgets, the bulk run dialog,
// the TestNinja page in Jira, and the Confluence byline and macro.
import React from 'react';
import { Badge } from '@/components/ui/controls';
import { cn, openLink } from '@/lib/utils';
import { StatusMark } from '@/components/kit';

export const ITEM_TONE = {
  Passed: 'success', Failed: 'danger', 'Not verified': 'warning', Testing: 'information', 'Not tested': 'neutral',
  Approved: 'success', 'Awaiting approval': 'warning', 'Changes requested': 'danger', Merged: 'neutral', 'No pull request': 'outline',
};

export function ItemStatus({ status, size = 'sm' }) {
  return <Badge tone={ITEM_TONE[status] || 'neutral'} size={size}>{status}</Badge>;
}

export function IssueLink({ site, issueKey, className }) {
  const url = site ? `${site.replace(/\/$/, '')}/browse/${issueKey}` : null;
  return (
    <a href={url || '#'} onClick={(e) => openLink(e, url)} className={cn('shrink-0 font-semibold', className)}>{issueKey}</a>
  );
}

export function Empty({ children }) {
  return <p className="m-0 px-4 py-6 text-center text-[13px] text-muted">{children}</p>;
}

export function ListCard({ children, className }) {
  return <ul className={cn('m-0 list-none divide-y divide-line overflow-hidden rounded-[14px] border border-line bg-surface p-0', className)}>{children}</ul>;
}

export function Row({ children, className }) {
  return <li className={cn('flex min-w-0 items-center gap-3 px-4 py-2.5 text-[13px] leading-5', className)}>{children}</li>;
}

// ------------------------------------------------------------------ the TestNinja page's cards
// A white card with its own header row (icon, title, count, an action on the right) and a body.
export function Panel({ icon, title, count, action, children, className, bodyClassName }) {
  return (
    <section className={cn('flex min-w-0 flex-col overflow-hidden rounded-2xl border border-line bg-surface', className)}>
      <header className="flex min-h-[52px] items-center gap-2.5 border-b border-line px-5 py-3">
        {icon && <span className="flex text-muted [&_svg]:size-[17px]">{icon}</span>}
        <h2 className="m-0 min-w-0 flex-1 truncate text-[15px] font-semibold leading-[22px]">
          {title}
          {count != null && <span className="ml-2 text-[13px] font-medium text-muted">{count}</span>}
        </h2>
        {action}
      </header>
      <div className={cn('flex min-w-0 flex-col', bodyClassName)}>{children}</div>
    </section>
  );
}

// One figure at the top of a view: icon and label, the number, a short line under it.
export function StatCard({ icon, label, value, note, tone, onClick }) {
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag type={onClick ? 'button' : undefined} onClick={onClick}
      className={cn('flex min-w-0 flex-col gap-1 rounded-2xl border border-line bg-surface px-5 py-4 text-left',
        onClick && 'cursor-pointer transition-colors duration-150 hover:border-line-strong')}>
      <span className="flex items-center gap-2 text-[13px] font-medium text-muted [&_svg]:size-4">{icon}{label}</span>
      <span className={cn('text-[30px] font-bold leading-9 tracking-[-0.025em]',
        tone === 'danger' ? 'text-danger-text' : tone === 'warning' ? 'text-warning-text' : tone === 'success' ? 'text-success-text' : 'text-fg')}>{value}</span>
      {note && <span className="truncate text-xs leading-4 text-muted">{note}</span>}
    </Tag>
  );
}

// A quiet "all good" or "nothing here" line inside a Panel.
export function PanelEmpty({ mark = 'empty', title, children }) {
  return (
    <div className="flex items-start gap-3 px-5 py-5">
      <StatusMark tone={mark} size={20} className="mt-px shrink-0" />
      <div className="min-w-0">
        {title && <p className="m-0 text-[13px] font-semibold leading-5 text-fg">{title}</p>}
        {children && <p className="m-0 text-[13px] leading-5 text-muted">{children}</p>}
      </div>
    </div>
  );
}

// A run's status line ("1 failed, 2 of 3 passed", "4 of 5 passed, 1 unverified", "Testing 2/6")
// read back into numbers and a tone, for the result bar and the mark beside each run.
export function runResult(line = '', state) {
  const n = (re) => { const m = line.match(re); return m ? m.slice(1).map(Number) : null; };
  if (state === 'running' || line.startsWith('Testing')) return { tone: 'information', label: line || 'Testing' };
  if (line === 'Queued') return { tone: 'information', label: 'Queued' };
  if (line === 'Cancelled') return { tone: 'neutral', label: 'Cancelled' };
  if (line === 'Run failed') return { tone: 'danger', label: 'Run failed' };
  let m = n(/(\d+) failed, (\d+) of (\d+) passed/);
  if (m) return { tone: 'danger', label: `${m[1]} failed`, failed: m[0], passed: m[1], total: m[2], other: Math.max(0, m[2] - m[0] - m[1]) };
  m = n(/(\d+) of (\d+) passed, (\d+) unverified/);
  if (m) return { tone: 'warning', label: `${m[2]} unverified`, passed: m[0], total: m[1], failed: 0, other: m[2] };
  m = n(/(\d+) of (\d+) passed/);
  if (m) return { tone: m[1] && m[0] === m[1] ? 'success' : 'neutral', label: 'All passed', passed: m[0], total: m[1], failed: 0, other: m[1] - m[0] };
  return { tone: 'neutral', label: line || '–' };
}

// Passed, failed and unverified as one thin bar, with "3 of 5 passed" beside it.
export function ResultBar({ result, className }) {
  if (!result?.total) return <span className={cn('text-xs text-muted', className)}>{result?.label}</span>;
  const part = (n, color) => (n ? <i className="block h-full" style={{ width: `${(100 * n) / result.total}%`, background: color }} /> : null);
  return (
    <span className={cn('flex min-w-0 items-center gap-2.5', className)}>
      <span className="flex h-1.5 w-20 shrink-0 gap-px overflow-hidden rounded-full bg-muted-bg">
        {part(result.passed, 'var(--tn-success)')}{part(result.failed, 'var(--tn-danger)')}{part(result.other, 'var(--tn-warning)')}
      </span>
      <span className="whitespace-nowrap text-xs text-fg-2">{result.passed} of {result.total} passed</span>
    </span>
  );
}
