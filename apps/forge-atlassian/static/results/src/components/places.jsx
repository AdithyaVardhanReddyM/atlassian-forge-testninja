// Places a run tests from: countries reached through TestNinja's exit points or a team's own
// proxy (backend places.py). Flags are the country's emoji flag; a screen key with a place is
// "desktop@de" (the runner marks every log line and recording that way).
import React, { useMemo, useState } from 'react';
import * as DropdownPrimitive from '@radix-ui/react-dropdown-menu';
import { Check, ChevronDown, Globe2, Search } from 'lucide-react';
import { cn } from '@/lib/utils';

export const flagOf = (cc) => (cc && /^[A-Za-z]{2}$/.test(cc)
  ? String.fromCodePoint(...[...cc.toUpperCase()].map((c) => 0x1f1a5 + c.charCodeAt(0))) : '');

export function Flag({ country, className }) {
  const f = flagOf(country);
  if (!f) return <Globe2 className={cn('size-3.5 shrink-0 text-muted', className)} aria-hidden="true" />;
  return <span aria-hidden="true" className={cn('inline-block shrink-0 text-[14px] leading-none', className)}>{f}</span>;
}

// "desktop@de" → { screen: 'desktop', place: 'de' }
export const splitSlot = (key = '') => {
  const i = String(key).indexOf('@');
  return i < 0 ? { screen: key, place: null } : { screen: key.slice(0, i), place: key.slice(i + 1) };
};
export const slotOf = (r) => (r.place ? `${r.screen}@${r.place}` : r.screen);
export const placeIn = (list, id) => (list || []).find((p) => p.id === id) || (id ? { id, name: id } : null);

// A result's place, next to its screen tag.
export function PlaceTag({ place }) {
  if (!place) return null;
  return (
    <span title={`Tested from ${place.label || place.name}`}
      className="inline-flex h-5 items-center gap-1 whitespace-nowrap rounded-full border border-line px-2 text-[11px] font-semibold text-fg-2">
      <Flag country={place.country} className="text-[12px]" />{place.name}
    </span>
  );
}

// Several places, picked from a searchable list. [] means TestNinja's own connection (the
// United States), shown as such.
export function PlacePicker({ places = [], value = [], onChange, max = 6, className, 'aria-label': ariaLabel = 'Test from' }) {
  const [query, setQuery] = useState('');
  const picked = value.map((id) => placeIn(places, id)).filter(Boolean);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return places.filter((p) => !q || `${p.name} ${p.city || ''} ${p.country}`.toLowerCase().includes(q));
  }, [places, query]);
  const own = shown.filter((p) => !p.builtin);
  const ours = shown.filter((p) => p.builtin);
  const toggle = (id) => {
    if (value.includes(id)) onChange(value.filter((x) => x !== id));
    else if (value.length < max) onChange([...value, id]);
  };
  const item = (p) => {
    const on = value.includes(p.id);
    return (
      <DropdownPrimitive.CheckboxItem key={p.id} checked={on} disabled={!on && value.length >= max}
        onSelect={(e) => { e.preventDefault(); toggle(p.id); }}
        className="relative flex cursor-pointer select-none items-center gap-2.5 rounded-lg py-[7px] pl-2.5 pr-8 text-sm text-fg outline-none data-[highlighted]:bg-muted-bg data-[disabled]:opacity-50">
        <Flag country={p.country} />
        <span className="truncate">{p.name}</span>
        {p.city && p.city !== p.name && <span className="shrink-0 truncate text-muted">{p.city}</span>}
        {!p.builtin && p.proxyHost && <span className="ml-auto shrink-0 truncate font-mono text-[11px] text-faint">{p.proxyHost}</span>}
        <DropdownPrimitive.ItemIndicator className="absolute right-2 inline-flex">
          <Check className="size-4 text-accent-text" strokeWidth={2.5} aria-hidden="true" />
        </DropdownPrimitive.ItemIndicator>
      </DropdownPrimitive.CheckboxItem>
    );
  };
  return (
    <DropdownPrimitive.Root onOpenChange={(open) => { if (!open) setQuery(''); }}>
      <DropdownPrimitive.Trigger aria-label={ariaLabel}
        className={cn('group inline-flex min-h-9 w-full items-center justify-between gap-2 rounded-[10px] border border-line-strong bg-surface py-1 pl-3 pr-2.5 text-left text-sm text-fg',
          'outline-none transition-[border-color,box-shadow] duration-150 hover:border-faint focus-visible:border-accent focus-visible:ring-[3px] focus-visible:ring-accent-ring',
          'data-[state=open]:border-accent data-[state=open]:ring-[3px] data-[state=open]:ring-accent-ring', className)}>
        <span className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          {picked.length ? picked.map((p) => (
            <span key={p.id} className="inline-flex items-center gap-1.5 whitespace-nowrap"><Flag country={p.country} />{p.name}</span>
          )) : (
            <span className="inline-flex items-center gap-1.5 text-fg-2"><Flag country="US" />United States <span className="text-muted">(default)</span></span>
          )}
        </span>
        <ChevronDown className="size-4 shrink-0 text-muted transition-transform duration-150 group-data-[state=open]:rotate-180" aria-hidden="true" />
      </DropdownPrimitive.Trigger>
      <DropdownPrimitive.Portal>
        <DropdownPrimitive.Content align="start" sideOffset={6} collisionPadding={8}
          className="z-50 flex max-h-[min(360px,var(--radix-dropdown-menu-content-available-height))] w-[var(--radix-dropdown-menu-trigger-width)] min-w-[260px] flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-pop data-[state=open]:animate-pop-in">
          <div className="flex items-center gap-2 border-b border-line px-3 py-2">
            <Search className="size-4 shrink-0 text-muted" aria-hidden="true" />
            <input value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => {
                if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  e.stopPropagation();
                  e.currentTarget.closest('[role=menu]')?.querySelector('[role=menuitemcheckbox]:not([data-disabled])')?.focus();
                } else if (e.key === 'Enter') {
                  e.preventDefault();
                  if (shown[0]) toggle(shown[0].id);
                } else if (e.key !== 'Escape' && e.key !== 'Tab') e.stopPropagation();
              }} autoFocus
              placeholder="Search countries" aria-label="Search countries"
              className="h-7 min-w-0 flex-1 border-0 bg-transparent text-sm text-fg outline-none placeholder:text-faint" />
            <span className="shrink-0 text-xs text-muted">{value.length} of {max}</span>
          </div>
          <div className="flex flex-col gap-px overflow-y-auto p-1">
            {own.length > 0 && <div className="px-2.5 pb-1 pt-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted">Your proxies</div>}
            {own.map(item)}
            {own.length > 0 && ours.length > 0 && <div className="px-2.5 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wide text-muted">TestNinja exit points</div>}
            {ours.map(item)}
            {!shown.length && <div className="px-2.5 py-3 text-[13px] text-muted">No country called “{query}”. Add your own proxy in settings.</div>}
          </div>
          {value.length > 0 && (
            <div className="flex items-center justify-between border-t border-line px-3 py-2 text-[13px]">
              <span className="text-muted">Each web check runs from every place</span>
              <button type="button" onClick={() => onChange([])} className="border-0 bg-transparent p-0 font-semibold text-link hover:underline">Clear</button>
            </div>
          )}
        </DropdownPrimitive.Content>
      </DropdownPrimitive.Portal>
    </DropdownPrimitive.Root>
  );
}
