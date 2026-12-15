// Buttons (shadcn pattern: one component, variants through class-variance-authority).
// primary: ninja orange, for the one main action in a view. secondary: outlined. subtle: text only.
// No glows or coloured shadows: the fill and the border carry the weight.
import React from 'react';
import { Slot } from '@radix-ui/react-slot';
import { cva } from 'class-variance-authority';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';

export const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-[10px] border font-medium transition-colors duration-150 select-none disabled:opacity-50 disabled:pointer-events-none [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'border-accent bg-accent text-on-accent font-semibold hover:bg-accent-hover hover:border-accent-hover active:bg-accent-pressed',
        secondary: 'border-line-strong bg-surface text-fg hover:bg-muted-bg active:bg-line',
        subtle: 'border-transparent bg-transparent text-fg-2 hover:bg-muted-bg hover:text-fg',
        danger: 'border-danger-text bg-danger-text text-white font-semibold hover:opacity-90',
        link: 'border-transparent bg-transparent text-link px-0 h-auto hover:underline',
      },
      size: {
        sm: 'h-8 px-3 text-[13px] [&_svg]:size-3.5',
        md: 'h-9 px-3.5 text-sm [&_svg]:size-4',
        lg: 'h-11 px-5 text-[15px] [&_svg]:size-4',
        icon: 'size-9 p-0 [&_svg]:size-4',
        'icon-sm': 'size-8 p-0 [&_svg]:size-4',
      },
    },
    // Links read as text: no button height or padding whatever the size.
    compoundVariants: [{ variant: 'link', class: 'h-auto px-0' }],
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
);

export const Button = React.forwardRef(function Button(
  { className, variant, size, asChild = false, loading = false, children, disabled, ...props }, ref,
) {
  const Comp = asChild ? Slot : 'button';
  return (
    <Comp ref={ref} className={cn(buttonVariants({ variant, size }), className)} disabled={disabled || loading}
      type={asChild ? undefined : (props.type || 'button')} {...props}>
      {loading ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
      {children}
    </Comp>
  );
});
