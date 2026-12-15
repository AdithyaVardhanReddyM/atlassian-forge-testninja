// Pieces shared by the settings tabs.
import React from 'react';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { StatusMark } from '@/components/kit';

// A tab's title row: heading and one line of help on the left, the tab's main action on the right.
export function SectionHead({ title, children, action }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h2 className="m-0 text-lg font-bold leading-[26px]">{title}</h2>
        {children && <p className="m-0 mt-0.5 max-w-[640px] text-fg-2">{children}</p>}
      </div>
      {action}
    </div>
  );
}

// A card's own heading (inside a section).
export function CardHead({ title, children, action, className }) {
  return (
    <div className={cn('flex items-start justify-between gap-3', className)}>
      <div className="min-w-0">
        <h3 className="m-0 text-[15px] font-bold leading-[22px]">{title}</h3>
        {children && <p className="m-0 text-[13px] leading-5 text-muted">{children}</p>}
      </div>
      {action}
    </div>
  );
}

// A row of steps joined by lines, each done, failed, warning, waiting or in progress. Used for a
// test account's sign-in check and for each pull request's route to a tested preview.
// steps: [{ label, state: 'done' | 'failed' | 'warning' | 'todo' | 'busy' }]
const LINE = { done: 'bg-success', failed: 'bg-danger', warning: 'bg-warning', todo: 'bg-line', busy: 'bg-line' };
const MARK = { done: 'success', failed: 'danger', warning: 'warning', todo: 'empty' };
const TEXT = { failed: 'text-danger-text font-semibold', warning: 'text-warning-text font-semibold', busy: 'text-info-text font-semibold' };

export function StepTrack({ steps, labelsBelow = false, className }) {
  const node = (s) => (s.state === 'busy'
    ? <Loader2 className="size-[18px] shrink-0 animate-spin text-info" aria-hidden="true" />
    : <StatusMark tone={MARK[s.state]} size={18} />);
  if (labelsBelow) {
    return (
      <div className={cn('flex flex-col gap-1.5', className)}>
        <div className="flex items-center gap-1.5">
          {steps.map((s, i) => (
            <React.Fragment key={s.label}>
              {i > 0 && <span className={cn('h-0.5 flex-1 rounded-full', LINE[s.state === 'todo' ? 'todo' : steps[i].state])} />}
              {node(s)}
            </React.Fragment>
          ))}
        </div>
        <div className="flex justify-between gap-2 text-xs leading-4 text-muted">
          {steps.map((s) => <span key={s.label} className={TEXT[s.state]}>{s.label}</span>)}
        </div>
      </div>
    );
  }
  return (
    <div className={cn('flex items-center gap-2 text-xs font-semibold', className)}>
      {steps.map((s, i) => (
        <React.Fragment key={s.label}>
          {i > 0 && <span className={cn('h-0.5 min-w-3 flex-1 rounded-full', LINE[s.state])} />}
          <span className={cn('inline-flex shrink-0 items-center gap-1.5', TEXT[s.state] || 'text-fg')}>{node(s)}{s.label}</span>
        </React.Fragment>
      ))}
    </div>
  );
}

// "Delete this? [Delete] [Cancel]" shown in place, instead of a dialog that could open out of
// view in Jira's tall settings iframe.
export function InlineConfirm({ children, confirmLabel = 'Delete', busy, onConfirm, onCancel }) {
  return (
    <div role="alertdialog" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-danger-line px-3.5 py-2.5 text-[13px] text-fg-2">
      <span>{children}</span>
      <span className="flex gap-2">
        <button type="button" onClick={onCancel} className="h-8 rounded-[9px] border border-transparent bg-transparent px-3 text-[13px] font-medium text-fg-2 hover:bg-muted-bg">Cancel</button>
        <button type="button" onClick={onConfirm} disabled={busy}
          className="h-8 rounded-[9px] border border-danger-text bg-danger-text px-3 text-[13px] font-semibold text-white hover:opacity-90 disabled:opacity-50">{confirmLabel}</button>
      </span>
    </div>
  );
}
