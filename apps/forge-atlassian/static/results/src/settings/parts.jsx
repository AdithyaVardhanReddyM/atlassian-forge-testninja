// Pieces shared by the settings tabs.
import React from 'react';
import { Loader2, Monitor, Smartphone, Tablet } from 'lucide-react';
import { ChromeLogo, EdgeLogo, FirefoxLogo, SafariLogo } from '@/components/brands';
import { cn } from '@/lib/utils';
import { StatusMark } from '@/components/kit';

// Where a run tests the preview: Chrome at three sizes, and the other browsers.
export const CHROME_SCREENS = [
  { value: 'desktop', label: 'Desktop', title: 'Chrome, 1440 × 900', icon: <Monitor aria-hidden="true" /> },
  { value: 'tablet', label: 'Tablet', title: 'Chrome, 820 × 1180', icon: <Tablet aria-hidden="true" /> },
  { value: 'phone', label: 'Phone', title: 'Chrome, 393 × 852', icon: <Smartphone aria-hidden="true" /> },
];
export const OTHER_BROWSERS = [
  { value: 'firefox', label: 'Firefox', title: 'Desktop Firefox, 1440 × 900', icon: <FirefoxLogo /> },
  { value: 'edge', label: 'Edge', title: 'Desktop Microsoft Edge, 1440 × 900', icon: <EdgeLogo /> },
  { value: 'safari', label: 'Safari', title: 'Safari on a cloud iPhone', icon: <SafariLogo /> },
];
const ALL_SCREENS = [...CHROME_SCREENS, ...OTHER_BROWSERS];
export const screenLabel = (v) => ALL_SCREENS.find((s) => s.value === v)?.label || v;

function Toggles({ label, options, value, onToggle }) {
  return (
    <div role="group" aria-label={label} className="inline-flex gap-0.5 self-start rounded-[10px] bg-muted-bg p-[3px]">
      {options.map((o) => {
        const on = value.includes(o.value);
        return (
          <button key={o.value} type="button" aria-pressed={on} title={o.title} onClick={() => onToggle(o.value)}
            className={cn('inline-flex h-[30px] items-center gap-1.5 rounded-lg border-0 px-3 text-[13px] font-medium transition-colors duration-150 [&_svg]:size-3.5',
              on ? 'bg-surface font-semibold text-fg shadow-[0_1px_2px_rgba(30,31,33,0.14)] dark:bg-line-strong' : 'bg-transparent text-muted hover:text-fg')}>
            {o.icon}{o.label}
          </button>
        );
      })}
    </div>
  );
}

// Two groups of toggles, Chrome sizes and other browsers, side by side when there is room.
// required: at least one screen stays on (agent runs); otherwise all may be off (presets).
export function ScreenPicker({ value, onChange, required = false }) {
  const toggle = (v) => {
    const next = value.includes(v) ? value.filter((x) => x !== v) : [...value, v];
    if (required && !next.length) return;
    onChange(ALL_SCREENS.map((s) => s.value).filter((x) => next.includes(x)));
  };
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-3">
      <div className="flex flex-col gap-1.5">
        <span className="flex items-center gap-1.5 text-xs font-medium text-muted"><ChromeLogo className="size-3" />Chrome</span>
        <Toggles label="Chrome screen sizes" options={CHROME_SCREENS} value={value} onToggle={toggle} />
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-muted">Other browsers</span>
        <Toggles label="Other browsers" options={OTHER_BROWSERS} value={value} onToggle={toggle} />
      </div>
    </div>
  );
}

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
