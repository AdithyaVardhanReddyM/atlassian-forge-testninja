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
