// TestNinja's own building blocks, shared by the results panel and the settings page:
// result wording and colours, status marks, the score ring, the brand mark, messages, stats,
// the copy button and the moving border shown while a run is in progress.
import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Check, Copy, Info, X } from 'lucide-react';
import { cn } from '@/lib/utils';
import RichText from '@/RichText.jsx';
import { Button } from './ui/button';

// Result wording (see docs/testninja-spec.md) and the tone each one uses.
export const STATUS = {
  passed: { label: 'Passed', tone: 'success' },
  failed: { label: 'Failed', tone: 'danger' },
  could_not_verify: { label: 'Could not verify', tone: 'warning' },
  not_tested: { label: 'Not tested', tone: 'neutral' },
  overridden: { label: 'Accepted', tone: 'discovery' },
  pending: { label: 'Waiting', tone: 'neutral' },
};

export const ACTIVE = ['queued', 'running'];

// TestNinja's verdict for a whole run: short and confident, readable at a glance.
export function verdictOf(run) {
  if (run.state === 'queued') return { label: 'Getting ready', tone: 'information' };
  if (run.state === 'running') return { label: 'On it', tone: 'information' };
  if (run.state === 'error') return { label: 'Run failed', tone: 'danger' };
  if (run.state === 'cancelled') return { label: 'Stopped', tone: 'neutral' };
  const c = run.counts || {};
  if (c.failed) return { label: 'Needs work', tone: 'danger' };
  const byHand = (run.results || []).filter((r) => r.byPerson && r.status === 'could_not_verify').length;
  if (c.could_not_verify && byHand === c.could_not_verify) return { label: 'Waiting for a person', tone: 'warning' };
  if (c.could_not_verify) return { label: 'Blocked', tone: 'warning' };
  const ok = (c.passed || 0) + (c.overridden || 0);
  const total = Object.values(c).reduce((a, b) => a + b, 0);
  if (ok > 0 && ok === total) return { label: 'All clear', tone: 'success' };
  return { label: 'Nothing tested', tone: 'neutral' };
}

// Tone to colour classes. Status colours are for marks, pills and text only.
export const TONE_TEXT = {
  success: 'text-success-text', danger: 'text-danger-text', warning: 'text-warning-text',
  information: 'text-info-text', discovery: 'text-discovery-text', neutral: 'text-fg-2',
};
export const TONE_FILL = {
  success: 'var(--tn-success)', danger: 'var(--tn-danger)', warning: 'var(--tn-warning)',
  information: 'var(--tn-info)', discovery: 'var(--tn-discovery)', neutral: 'var(--tn-border-strong)',
  active: 'var(--tn-info)', empty: 'var(--tn-muted-bg)',
};

// A filled disc with a knocked-out glyph: check, cross, exclamation or info.
export function StatusMark({ tone, size = 18, className, label }) {
  const fill = TONE_FILL[tone] || TONE_FILL.neutral;
  const ink = tone === 'warning' ? 'var(--tn-on-warning)' : '#ffffff';
  const a11y = label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': true };
  if (!tone || tone === 'neutral' || tone === 'empty') {
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" className={className} {...a11y}>
        <circle cx="12" cy="12" r="10" fill="none" stroke="var(--tn-border-strong)" strokeWidth="2" />
      </svg>
    );
  }
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className={className} {...a11y}>
      <circle cx="12" cy="12" r="11" fill={fill} />
      {(tone === 'success' || tone === 'discovery') && <path d="m7.5 12.2 3 3 6-6.6" fill="none" stroke={ink} strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />}
      {tone === 'danger' && <path d="m8.6 8.6 6.8 6.8M15.4 8.6l-6.8 6.8" fill="none" stroke={ink} strokeWidth="2.6" strokeLinecap="round" />}
      {tone === 'warning' && <><path d="M12 6.8v6.4" fill="none" stroke={ink} strokeWidth="2.6" strokeLinecap="round" /><circle cx="12" cy="17" r="1.5" fill={ink} /></>}
      {tone === 'information' && <><path d="M12 10.8v6.4" fill="none" stroke={ink} strokeWidth="2.6" strokeLinecap="round" /><circle cx="12" cy="7.2" r="1.5" fill={ink} /></>}
    </svg>
  );
}

// The app's mascot, from the app icon.
export function NinjaMark({ size = 28, className }) {
  return <img src="./ninja.png" alt="" width={size} height={size} className={cn('block shrink-0', className)} style={{ borderRadius: size * 0.28 }} />;
}

// Counts up to `value` when it first appears or changes. Respects reduced motion.
export function NumberTicker({ value, duration = 700 }) {
  const [shown, setShown] = useState(value);
  const from = useRef(0);
  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (reduce || typeof value !== 'number') { setShown(value); return undefined; }
    const start = performance.now();
    const a = from.current;
    let raf;
    const step = (now) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - (1 - t) ** 3;
      setShown(Math.round(a + (value - a) * eased));
      if (t < 1) raf = requestAnimationFrame(step);
      else from.current = value;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return <>{shown}</>;
}

// One arc per criterion, coloured by its result: the whole run at a glance. Arcs are buttons
// that jump to the criterion.
export function ScoreRing({ results, current, value, total, label, onPick, size = 104 }) {
  const stroke = 10;
  const r = (size - stroke) / 2 - 1;
  const c = 2 * Math.PI * r;
  const n = Math.max(results.length, 1);
  const gap = n > 1 ? stroke + 5 : 0;
  const seg = Math.max(0.5, c / n - gap);
  const allClear = total > 0 && results.every((x) => x.status === 'passed' || x.status === 'overridden');
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--tn-muted-bg)" strokeWidth={stroke} />
        <g transform={`rotate(-90 ${size / 2} ${size / 2})`}>
          {results.map((res, i) => {
            const tone = res.status === 'pending' ? (res.position === current ? 'active' : 'empty') : STATUS[res.status]?.tone;
            return (
              <circle key={res.position} cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} strokeLinecap="round"
                stroke={TONE_FILL[tone]} strokeDasharray={`${seg} ${c - seg}`} strokeDashoffset={-(i * (c / n)) - gap / 2}
                className="transition-[stroke] duration-500" style={{ cursor: onPick ? 'pointer' : undefined, pointerEvents: 'stroke' }}
                onClick={() => onPick?.(res)}>
                <title>{`Criterion ${res.number ?? res.position}${res.screen && res.screen !== 'desktop' ? ` (${res.screen})` : ''}: ${STATUS[res.status]?.label}`}</title>
              </circle>
            );
          })}
        </g>
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        {allClear ? (
          <span className="flex size-10 items-center justify-center rounded-full bg-success"><Check className="size-5 text-white" strokeWidth={3} /></span>
        ) : (
          <>
            <span className="text-[28px] font-extrabold leading-[30px] tracking-[-0.02em] text-fg">
              <NumberTicker value={value} /><span className="text-base font-semibold text-faint">/{total}</span>
            </span>
            <span className="text-[11px] font-medium leading-[14px] text-muted">{label}</span>
          </>
        )}
      </div>
    </div>
  );
}

// Messages: white with a hairline border, the tone carried by the icon and the title.
export function Message({ tone = 'information', title, children, onClose, action, className }) {
  const Icon = { danger: X, warning: AlertTriangle, success: Check }[tone] || Info;
  const iconClass = {
    danger: 'bg-danger text-white', warning: 'bg-warning text-on-warning', success: 'bg-success text-white',
  }[tone] || 'bg-info text-white';
  return (
    <div role={tone === 'danger' ? 'alert' : 'status'} className={cn('flex gap-3 rounded-[14px] border border-line bg-surface px-4 py-3', className)}>
      <span className={cn('mt-0.5 flex size-[18px] shrink-0 items-center justify-center rounded-full', iconClass)}>
        <Icon className="size-3" strokeWidth={3} aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1 text-[13px] leading-5 text-fg-2">
        {title && <strong className="block text-sm font-semibold text-fg">{title}</strong>}
        {typeof children === 'string' ? <RichText text={children} /> : children}
      </div>
      {action}
      {onClose && <Button variant="subtle" size="sm" onClick={onClose}>Dismiss</Button>}
    </div>
  );
}

// Icon, small label, value: used in the run's stat strip and the settings overview.
export function Stat({ icon, label, value, className, ...props }) {
  return (
    <div className={cn('flex min-w-0 items-center gap-2.5', className)} {...props}>
      {icon && <span className="text-muted [&_svg]:size-[18px]">{icon}</span>}
      <div className="min-w-0">
        <dt className="truncate text-xs leading-4 text-muted">{label}</dt>
        <dd className="m-0 truncate font-semibold text-fg">{value}</dd>
      </div>
    </div>
  );
}

// Copy text from inside the Jira iframe: the clipboard API may be blocked there, so fall back to
// selecting the text and asking the browser to copy it.
export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch { ok = false; }
    document.body.removeChild(area);
    return ok;
  }
}

export function CopyButton({ text, label = 'Copy', className, variant = 'secondary', size = 'sm', iconOnly }) {
  const [state, setState] = useState(null);
  const copy = async () => {
    setState((await copyText(text)) ? 'Copied' : 'Select and copy');
    setTimeout(() => setState(null), 1800);
  };
  return (
    <Button variant={variant} size={iconOnly ? 'icon-sm' : size} className={className} onClick={copy}
      aria-label={iconOnly ? (state || label) : undefined} title={iconOnly ? (state || label) : undefined}>
      {state === 'Copied' ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
      {!iconOnly && (state || label)}
    </Button>
  );
}

// The moving light around a card while a run is in progress (see .tn-beam in styles.css).
export function Beam({ on, children, className }) {
  if (!on) return children;
  return <div className={cn('tn-beam', className)}>{children}</div>;
}

// Loading placeholder for the panel: a soft sweep, never a pulse.
export function Skeleton({ className }) {
  return <div className={cn('tn-skeleton', className)} />;
}

// Initials on a stable colour per name, from Jira's avatar palette.
const AVATAR = ['#1f845a', '#0c66e4', '#6e5dc6', '#c4420a', '#ae2e24', '#206a83', '#5b7f24', '#943d73'];
export const initials = (label = '') => label.split(/\s+/).filter(Boolean).map((w) => w[0]).join('').slice(0, 2).toUpperCase();
export const avatarColor = (label = '') => AVATAR[[...label].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7) % AVATAR.length];

export function Avatar({ label, size = 36, square, className }) {
  return (
    <span aria-hidden="true" className={cn('inline-flex shrink-0 items-center justify-center font-bold text-white', square ? 'rounded-[30%]' : 'rounded-full', className)}
      style={{ width: size, height: size, background: avatarColor(label), fontSize: Math.round(size * 0.36) }}>
      {initials(label)}
    </span>
  );
}
