// Inline icons on a 16px grid, drawn in the style of Atlassian's icon set: solid status marks,
// 1.5px strokes elsewhere, currentColor everywhere so CSS decides the colour.
import React from 'react';

const svg = (p) => ({ width: 16, height: 16, viewBox: '0 0 16 16', 'aria-hidden': true, focusable: 'false', ...p });
const stroke = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round', strokeLinejoin: 'round' };

// Status marks: a filled disc with a knocked-out glyph.
export const CheckCircle = (p) => (
  <svg {...svg(p)}><circle cx="8" cy="8" r="7" fill="currentColor" /><path d="M5 8.2l2 2 4-4.4" fill="none" stroke="var(--tn-on-mark, #fff)" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
);
export const CrossCircle = (p) => (
  <svg {...svg(p)}><circle cx="8" cy="8" r="7" fill="currentColor" /><path d="M5.6 5.6l4.8 4.8M10.4 5.6l-4.8 4.8" fill="none" stroke="var(--tn-on-mark, #fff)" strokeWidth="1.6" strokeLinecap="round" /></svg>
);
export const WarnCircle = (p) => (
  <svg {...svg(p)}><circle cx="8" cy="8" r="7" fill="currentColor" /><path d="M8 4.6v4" fill="none" stroke="var(--tn-on-warn, #172b4d)" strokeWidth="1.7" strokeLinecap="round" /><circle cx="8" cy="11.1" r="1" fill="var(--tn-on-warn, #172b4d)" /></svg>
);
export const InfoCircle = (p) => (
  <svg {...svg(p)}><circle cx="8" cy="8" r="7" fill="currentColor" /><path d="M8 7.2v4" fill="none" stroke="var(--tn-on-mark, #fff)" strokeWidth="1.7" strokeLinecap="round" /><circle cx="8" cy="4.9" r="1" fill="var(--tn-on-mark, #fff)" /></svg>
);
export const EmptyCircle = (p) => (
  <svg {...svg(p)}><circle cx="8" cy="8" r="6.25" fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>
);

export const Play = (p) => <svg {...svg(p)}><path d="M5.5 3.8v8.4L12 8z" fill="currentColor" /></svg>;
export const More = (p) => <svg {...svg(p)}><circle cx="3.5" cy="8" r="1.3" fill="currentColor" /><circle cx="8" cy="8" r="1.3" fill="currentColor" /><circle cx="12.5" cy="8" r="1.3" fill="currentColor" /></svg>;
export const Chevron = (p) => <svg {...svg(p)}><path d="M6 4l4 4-4 4" {...stroke} /></svg>;
export const Pencil = (p) => <svg {...svg(p)}><path d="M10.5 2.8l2.7 2.7-7.6 7.6H2.9v-2.7z" {...stroke} /></svg>;
export const Trash = (p) => <svg {...svg(p)}><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5" {...stroke} /></svg>;
export const Plus = (p) => <svg {...svg(p)}><path d="M8 3v10M3 8h10" {...stroke} /></svg>;
export const External = (p) => <svg {...svg(p)}><path d="M9 3h4v4M13 3L7.5 8.5M11.5 9.5V13h-8.5V4.5H6.5" {...stroke} /></svg>;

export const Desktop = (p) => <svg {...svg(p)}><rect x="1.75" y="2.75" width="12.5" height="8.5" rx="1.25" {...stroke} /><path d="M5.5 13.5h5M8 11.25v2.25" {...stroke} /></svg>;
export const Tablet = (p) => <svg {...svg(p)}><rect x="3.25" y="1.75" width="9.5" height="12.5" rx="1.5" {...stroke} /><path d="M7.25 12h1.5" {...stroke} /></svg>;
export const Phone = (p) => <svg {...svg(p)}><rect x="4.75" y="1.75" width="6.5" height="12.5" rx="1.5" {...stroke} /><path d="M7.4 12h1.2" {...stroke} /></svg>;
export const Person = (p) => <svg {...svg(p)}><circle cx="8" cy="5.5" r="2.75" {...stroke} /><path d="M2.75 13.5c.6-2.6 2.7-4 5.25-4s4.65 1.4 5.25 4" {...stroke} /></svg>;
export const Note = (p) => <svg {...svg(p)}><path d="M3 2.75h10v7.5l-3 3H3z" {...stroke} /><path d="M10 13.25V10.25h3M5.5 6h5M5.5 8.5h3" {...stroke} /></svg>;
export const Triangle = (p) => <svg {...svg(p)}><path d="M8 2.5l6.2 10.75H1.8z" fill="currentColor" /></svg>;
export const Globe = (p) => <svg {...svg(p)}><circle cx="8" cy="8" r="6.25" {...stroke} /><path d="M1.75 8h12.5M8 1.75c1.9 2.1 1.9 10.4 0 12.5M8 1.75c-1.9 2.1-1.9 10.4 0 12.5" {...stroke} /></svg>;
export const EyeOff = (p) => <svg {...svg(p)}><path d="M2 2l12 12M6.6 6.7a2 2 0 002.7 2.7M4.3 4.5C2.9 5.4 2 6.6 1.75 8c.75 2.7 3.25 4.5 6.25 4.5 1.2 0 2.3-.3 3.25-.8M7 3.6l1-.1c3 0 5.5 1.8 6.25 4.5-.2.8-.6 1.6-1.15 2.25" {...stroke} /></svg>;
export const Clock = (p) => <svg {...svg(p)}><circle cx="8" cy="8" r="6.25" {...stroke} /><path d="M8 4.75V8l2.25 1.5" {...stroke} /></svg>;
export const Stop = (p) => <svg {...svg(p)}><rect x="4" y="4" width="8" height="8" rx="1.5" fill="currentColor" /></svg>;
export const Sliders = (p) => <svg {...svg(p)}><path d="M2.5 4.5h6M11.5 4.5h2M2.5 11.5h2M7.5 11.5h6" {...stroke} /><circle cx="10" cy="4.5" r="1.5" {...stroke} /><circle cx="6" cy="11.5" r="1.5" {...stroke} /></svg>;
export const Refresh = (p) => <svg {...svg(p)}><path d="M13 8a5 5 0 11-1.46-3.54M13.25 2.5v2.75H10.5" {...stroke} /></svg>;
export const Terminal = (p) => <svg {...svg(p)}><rect x="1.75" y="2.75" width="12.5" height="10.5" rx="1.5" {...stroke} /><path d="M4.75 6.25L6.75 8l-2 1.75M8.5 10h2.75" {...stroke} /></svg>;
// Requests: one arrow out, one arrow back.
export const Network = (p) => <svg {...svg(p)}><path d="M5 13.5v-11M2.5 5L5 2.5 7.5 5M11 2.5v11M8.5 11l2.5 2.5 2.5-2.5" {...stroke} /></svg>;
export const Branch = (p) => <svg {...svg(p)}><path d="M4 2v8.1" {...stroke} /><circle cx="12" cy="4" r="1.9" {...stroke} /><circle cx="4" cy="12" r="1.9" {...stroke} /><path d="M12 5.9a6 6 0 01-6 6.1" {...stroke} /></svg>;
export const Commit = (p) => <svg {...svg(p)}><circle cx="8" cy="8" r="2.5" {...stroke} /><path d="M1.75 8h3.75M10.5 8h3.75" {...stroke} /></svg>;
// Git pull request: the source branch line, and the change flowing back into the target.
export const PullRequest = (p) => <svg {...svg(p)}><circle cx="4" cy="3.75" r="1.9" {...stroke} /><circle cx="12" cy="12.25" r="1.9" {...stroke} /><path d="M4 5.65v8.6" {...stroke} /><path d="M12 10.35V5.75a1.75 1.75 0 00-1.75-1.75H7.5" {...stroke} /><path d="M9.25 2.25L7.5 4l1.75 1.75" {...stroke} /></svg>;
export const Shield = (p) => <svg {...svg(p)}><path d="M8 1.75l5 2v4c0 3.1-2.1 5.4-5 6.5-2.9-1.1-5-3.4-5-6.5v-4z" {...stroke} /><path d="M5.75 8l1.6 1.6 3-3.2" {...stroke} /></svg>;
export const Check = (p) => <svg {...svg(p)}><path d="M3.5 8.5l3 3 6-7" {...stroke} strokeWidth="1.8" /></svg>;
