// Dropdown (Radix Select, shadcn style) that replaces the browser's native <select>: one chevron,
// a menu that matches the app, a check on the chosen item and full keyboard support.
//
// Usage: <Select value={v} onValueChange={setV} options={[{ value, label, hint, icon }]} />
// The menu opens below the trigger and flips above it when the Jira iframe has no room below.
import React from 'react';
import * as SelectPrimitive from '@radix-ui/react-select';
import { Check, ChevronDown } from 'lucide-react';
import { cn } from '@/lib/utils';

export const Select = React.forwardRef(function Select(
  { value, onValueChange, options, placeholder = 'Choose', id, className, disabled, 'aria-label': ariaLabel, 'aria-invalid': invalid, renderValue },
  ref,
) {
  const current = options.find((o) => o.value === value);
  return (
    <SelectPrimitive.Root value={value} onValueChange={onValueChange} disabled={disabled}>
      <SelectPrimitive.Trigger ref={ref} id={id} aria-label={ariaLabel} aria-invalid={invalid}
        className={cn('group inline-flex h-9 w-full items-center justify-between gap-2 rounded-[10px] border border-line-strong bg-surface pl-3 pr-2.5 text-left text-sm text-fg',
          'outline-none transition-[border-color,box-shadow] duration-150 hover:border-faint',
          'focus-visible:border-accent focus-visible:ring-[3px] focus-visible:ring-accent-ring data-[state=open]:border-accent data-[state=open]:ring-[3px] data-[state=open]:ring-accent-ring',
          'disabled:opacity-60 data-[placeholder]:text-faint', className)}>
        <span className="flex min-w-0 items-center gap-2 truncate">
          {current ? (renderValue ? renderValue(current) : <OptionLabel option={current} />) : <SelectPrimitive.Value placeholder={placeholder} />}
        </span>
        <SelectPrimitive.Icon asChild>
          <ChevronDown className="size-4 text-muted transition-transform duration-150 group-data-[state=open]:rotate-180" aria-hidden="true" />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content position="popper" sideOffset={6} collisionPadding={8}
          className="z-50 max-h-[min(320px,var(--radix-select-content-available-height))] min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-xl border border-line bg-surface p-1 shadow-pop data-[state=open]:animate-pop-in">
          <SelectPrimitive.Viewport className="flex flex-col gap-px">
            {options.map((o) => (
              <SelectPrimitive.Item key={o.value} value={o.value} disabled={o.disabled}
                className="relative flex cursor-pointer select-none items-center gap-2 rounded-lg py-[7px] pl-2.5 pr-8 text-sm text-fg outline-none data-[highlighted]:bg-muted-bg data-[disabled]:opacity-50">
                <SelectPrimitive.ItemText asChild><span className="flex min-w-0 items-center gap-2"><OptionLabel option={o} /></span></SelectPrimitive.ItemText>
                <SelectPrimitive.ItemIndicator className="absolute right-2 inline-flex">
                  <Check className="size-4 text-accent-text" strokeWidth={2.5} aria-hidden="true" />
                </SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
});

function OptionLabel({ option }) {
  return (
    <>
      {option.icon}
      <span className="truncate">{option.label}</span>
      {option.hint && <span className="shrink-0 text-muted">{option.hint}</span>}
    </>
  );
}
