// Small helpers shared by every view.
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';
import { router } from '@forge/bridge';

// Join class names; later Tailwind classes win over earlier ones (shadcn's `cn`).
export const cn = (...inputs) => twMerge(clsx(inputs));

// "4 min ago", "5 h ago", "3 days ago", or a date for anything older than a week.
export function ago(iso) {
  if (!iso) return '';
  const mins = Math.round((Date.now() - new Date(iso)) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  if (mins < 48 * 60) return `${Math.round(mins / 60)} h ago`;
  if (mins < 7 * 24 * 60) return `${Math.round(mins / 1440)} days ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

// 0:39 style clock for positions in the recording.
export function clock(s) {
  if (s == null) return '';
  const t = Math.max(0, Math.round(s));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
}

// "1 min 5 s" for how long something took.
export function duration(s) {
  if (s == null) return '';
  const t = Math.max(0, Math.round(s));
  const m = Math.floor(t / 60);
  return m ? `${m} min ${t % 60} s` : `${t} s`;
}

export const secondsBetween = (a, b) => (a && b ? Math.max(0, (new Date(b) - new Date(a)) / 1000) : null);

// Links inside Jira must open through the bridge: the iframe cannot navigate the top window.
export function openLink(e, url) {
  e?.preventDefault?.();
  if (url) router.open(url).catch(() => {});
}

export const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
