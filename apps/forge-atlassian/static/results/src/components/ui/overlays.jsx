// Menus and tooltips (Radix primitives in shadcn style). Destructive actions confirm in place
// (settings/parts.jsx InlineConfirm): a modal could open out of view in Jira's tall iframe.
import React from 'react';
import * as DropdownPrimitive from '@radix-ui/react-dropdown-menu';
import * as TooltipPrimitive from '@radix-ui/react-tooltip';
import { cn } from '@/lib/utils';

// ---------------------------------------------------------------- tooltip

export const TooltipProvider = ({ children }) => (
  <TooltipPrimitive.Provider delayDuration={250} skipDelayDuration={100}>{children}</TooltipPrimitive.Provider>
);

export function Tooltip({ content, children, side = 'top' }) {
  if (!content) return children;
  return (
    <TooltipPrimitive.Root>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content side={side} sideOffset={6} collisionPadding={8}
          className="z-50 max-w-[260px] rounded-lg bg-fg px-2.5 py-1.5 text-xs leading-[18px] text-bg data-[state=delayed-open]:animate-pop-in">
          {content}
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  );
}

// ---------------------------------------------------------------- dropdown menu

export const Menu = DropdownPrimitive.Root;
export const MenuTrigger = DropdownPrimitive.Trigger;

export function MenuContent({ className, align = 'end', ...props }) {
  return (
    <DropdownPrimitive.Portal>
      <DropdownPrimitive.Content align={align} sideOffset={6} collisionPadding={8}
        className={cn('z-50 min-w-[180px] rounded-xl border border-line bg-surface p-1 shadow-pop data-[state=open]:animate-pop-in', className)} {...props} />
    </DropdownPrimitive.Portal>
  );
}

export function MenuItem({ className, danger, icon, children, ...props }) {
  return (
    <DropdownPrimitive.Item
      className={cn('flex cursor-pointer select-none items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-sm outline-none data-[highlighted]:bg-muted-bg data-[disabled]:opacity-50 [&_svg]:size-4',
        danger ? 'text-danger-text' : 'text-fg', className)} {...props}>
      {icon}{children}
    </DropdownPrimitive.Item>
  );
}

export const MenuSeparator = () => <DropdownPrimitive.Separator className="-mx-1 my-1 h-px bg-line" />;
