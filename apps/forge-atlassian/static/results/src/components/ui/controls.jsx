// Form controls in the shadcn style: Input, Textarea, Field (label, hint, error), Switch,
// Segmented (a radio group that looks like a pill switcher), Badge and Card.
import React, { useId } from 'react';
import * as SwitchPrimitive from '@radix-ui/react-switch';
import { cva } from 'class-variance-authority';
import { cn } from '@/lib/utils';

const control = 'w-full rounded-[10px] border border-line-strong bg-surface px-3 text-sm text-fg placeholder:text-faint '
  + 'transition-[border-color,box-shadow] duration-150 outline-none hover:border-faint '
  + 'focus-visible:border-accent focus-visible:ring-[3px] focus-visible:ring-accent-ring focus-visible:outline-none '
  + 'aria-invalid:border-danger aria-invalid:ring-danger-soft disabled:opacity-60';

export const Input = React.forwardRef(function Input({ className, mono, ...props }, ref) {
  return <input ref={ref} className={cn(control, 'h-9', mono && 'font-mono text-[13px]', className)} {...props} />;
});

export const Textarea = React.forwardRef(function Textarea({ className, ...props }, ref) {
  return <textarea ref={ref} className={cn(control, 'min-h-[64px] py-2 leading-[22px] resize-y', className)} {...props} />;
});

// A labelled control. The child gets the id, so clicking the label focuses it.
export function Field({ label, optional, hint, error, className, children, wide }) {
  const id = useId();
  const child = React.Children.only(children);
  return (
    <div className={cn('flex flex-col gap-1.5', wide && 'col-span-full', className)}>
      <label htmlFor={id} className="text-[13px] font-medium leading-5 text-fg">
        {label}{optional && <span className="ml-1.5 font-normal text-muted">optional</span>}
      </label>
      {React.cloneElement(child, { id, 'aria-invalid': error ? true : undefined })}
      {error ? <p className="text-xs leading-[18px] text-danger-text">{error}</p>
        : hint ? <p className="text-xs leading-[18px] text-muted">{hint}</p> : null}
    </div>
  );
}

export const Switch = React.forwardRef(function Switch({ className, ...props }, ref) {
  return (
    <SwitchPrimitive.Root ref={ref}
      className={cn('peer inline-flex h-[22px] w-[38px] shrink-0 items-center rounded-full border-0 p-[2px] transition-colors duration-150',
        'bg-line-strong data-[state=checked]:bg-accent disabled:opacity-50', className)} {...props}>
      <SwitchPrimitive.Thumb className="block size-[18px] rounded-full bg-white shadow-[0_1px_3px_rgba(0,0,0,0.25)] transition-transform duration-150 data-[state=checked]:translate-x-4" />
    </SwitchPrimitive.Root>
  );
});

// Pill switcher for a few mutually exclusive options (Desktop / Tablet / Phone).
export function Segmented({ value, onChange, options, label, size = 'md', className }) {
  return (
    <div role="radiogroup" aria-label={label} className={cn('inline-flex max-w-full gap-0.5 self-start overflow-x-auto rounded-[10px] bg-muted-bg p-[3px]', className)}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button key={o.value} type="button" role="radio" aria-checked={on} title={o.title} onClick={() => onChange(o.value)}
            className={cn('inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border-0 font-medium transition-colors duration-150 [&_svg]:size-3.5',
              size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-[30px] px-3 text-[13px]',
              on ? 'bg-surface text-fg font-semibold shadow-[0_1px_2px_rgba(30,31,33,0.14)] dark:bg-line-strong' : 'bg-transparent text-muted hover:text-fg')}>
            {o.icon}{o.label}
          </button>
        );
      })}
    </div>
  );
}

// Like Segmented, but several options can be on at once (at least one always stays on).
export function MultiSegmented({ value, onChange, options, label, size = 'md', className }) {
  const toggle = (v) => {
    const next = value.includes(v) ? value.filter((x) => x !== v) : [...value, v];
    if (next.length) onChange(options.map((o) => o.value).filter((x) => next.includes(x)));
  };
  return (
    <div role="group" aria-label={label} className={cn('inline-flex max-w-full gap-0.5 self-start overflow-x-auto rounded-[10px] bg-muted-bg p-[3px]', className)}>
      {options.map((o) => {
        const on = value.includes(o.value);
        return (
          <button key={o.value} type="button" aria-pressed={on} title={o.title} onClick={() => toggle(o.value)}
            className={cn('inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border-0 font-medium transition-colors duration-150 [&_svg]:size-3.5',
              size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-[30px] px-3 text-[13px]',
              on ? 'bg-surface text-fg font-semibold shadow-[0_1px_2px_rgba(30,31,33,0.14)] dark:bg-line-strong' : 'bg-transparent text-muted hover:text-fg')}>
            {o.icon}{o.label}
          </button>
        );
      })}
    </div>
  );
}

export const badgeVariants = cva('inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-semibold [&_svg]:size-3', {
  variants: {
    tone: {
      success: 'bg-success-soft text-success-text',
      danger: 'bg-danger-soft text-danger-text',
      warning: 'bg-warning-soft text-warning-text',
      information: 'bg-info-soft text-info-text',
      discovery: 'bg-discovery-soft text-discovery-text',
      neutral: 'bg-muted-bg text-fg-2',
      outline: 'border border-line text-fg-2',
    },
    size: { sm: 'h-5 px-2 text-[11px]', md: 'h-6 px-2.5 text-xs' },
  },
  defaultVariants: { tone: 'neutral', size: 'md' },
});

export function Badge({ tone, size, className, ...props }) {
  return <span className={cn(badgeVariants({ tone, size }), className)} {...props} />;
}

export function Card({ className, as: Tag = 'section', ...props }) {
  return <Tag className={cn('rounded-2xl border border-line bg-surface', className)} {...props} />;
}

export function Kbd({ children }) {
  return <kbd className="inline-flex h-5 min-w-5 items-center justify-center rounded-[5px] border border-b-2 border-line-strong px-1 font-sans text-[11px] font-medium text-fg-2">{children}</kbd>;
}
