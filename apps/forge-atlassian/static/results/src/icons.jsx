// Small inline icons (16px grid, currentColor) so the panel needs no icon font or extra egress.
import React from 'react';

const base = { width: 16, height: 16, viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor',
  strokeWidth: 1.6, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true };

export const Check = (p) => <svg {...base} {...p}><path d="M3.5 8.5l3 3 6-7" /></svg>;
export const Cross = (p) => <svg {...base} {...p}><path d="M4.5 4.5l7 7M11.5 4.5l-7 7" /></svg>;
export const Alert = (p) => <svg {...base} {...p}><path d="M8 5v3.5M8 11h.01" /><path d="M7.1 2.3L1.6 12a1 1 0 00.9 1.5h11a1 1 0 00.9-1.5L8.9 2.3a1 1 0 00-1.8 0z" /></svg>;
export const Dash = (p) => <svg {...base} {...p}><path d="M4.5 8h7" /></svg>;
export const Play = (p) => <svg {...base} {...p} fill="currentColor" stroke="none"><path d="M5 3.5v9l7-4.5z" /></svg>;
export const Refresh = (p) => <svg {...base} {...p}><path d="M13 8a5 5 0 11-1.5-3.6M13 2.5V5h-2.5" /></svg>;
export const Stop = (p) => <svg {...base} {...p} fill="currentColor" stroke="none"><rect x="4" y="4" width="8" height="8" rx="1.5" /></svg>;
export const Chevron = (p) => <svg {...base} {...p}><path d="M6 4l4 4-4 4" /></svg>;
export const Desktop = (p) => <svg {...base} {...p}><rect x="1.5" y="2.5" width="13" height="8.5" rx="1.2" /><path d="M5.5 13.5h5M8 11v2.5" /></svg>;
export const Tablet = (p) => <svg {...base} {...p}><rect x="3" y="1.5" width="10" height="13" rx="1.5" /><path d="M7.2 12.3h1.6" /></svg>;
export const Phone = (p) => <svg {...base} {...p}><rect x="4.5" y="1.5" width="7" height="13" rx="1.5" /><path d="M7.3 12.3h1.4" /></svg>;
export const Link = (p) => <svg {...base} {...p}><path d="M6.5 9.5l3-3M7 4.5l1-1a2.5 2.5 0 013.5 3.5l-1 1M9 11.5l-1 1A2.5 2.5 0 014.5 9l1-1" /></svg>;
export const Pencil = (p) => <svg {...base} {...p}><path d="M10.5 2.5l3 3-8 8H2.5v-3z" /></svg>;
export const Terminal = (p) => <svg {...base} {...p}><rect x="1.5" y="2.5" width="13" height="11" rx="1.5" /><path d="M4.5 6l2 2-2 2M8 10.5h3" /></svg>;
export const Globe = (p) => <svg {...base} {...p}><circle cx="8" cy="8" r="6" /><path d="M2 8h12M8 2c1.8 2 1.8 10 0 12M8 2c-1.8 2-1.8 10 0 12" /></svg>;
export const EyeOff = (p) => <svg {...base} {...p}><path d="M2 2l12 12M6.6 6.7a2 2 0 002.7 2.7M4.2 4.4C2.8 5.3 1.8 6.6 1.5 8c.8 2.8 3.4 4.5 6.5 4.5 1.2 0 2.3-.3 3.3-.8M7 3.6c.3 0 .7-.1 1-.1 3.1 0 5.7 1.7 6.5 4.5-.2.8-.6 1.6-1.2 2.3" /></svg>;
export const Frames = (p) => <svg {...base} {...p}><rect x="1.5" y="3" width="5.5" height="4" rx=".8" /><rect x="9" y="3" width="5.5" height="4" rx=".8" /><rect x="1.5" y="9" width="5.5" height="4" rx=".8" /><rect x="9" y="9" width="5.5" height="4" rx=".8" /></svg>;
export const Clock = (p) => <svg {...base} {...p}><circle cx="8" cy="8" r="6" /><path d="M8 4.8V8l2.2 1.4" /></svg>;
export const Spark = (p) => <svg {...base} {...p}><path d="M8 1.5v3M8 11.5v3M1.5 8h3M11.5 8h3M3.4 3.4l2.1 2.1M10.5 10.5l2.1 2.1M3.4 12.6l2.1-2.1M10.5 5.5l2.1-2.1" /></svg>;
export const Key = (p) => <svg {...base} {...p}><circle cx="5.5" cy="10.5" r="3" /><path d="M7.7 8.3L13.5 2.5M11.5 4.5l1.5 1.5M10 6l1.2 1.2" /></svg>;
