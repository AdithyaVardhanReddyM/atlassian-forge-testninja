// Two pictures of the same screen compared: a design next to what was built, or one platform
// next to another. Shared by design drift, platform differences and the app map's screen view.
//
//   CompareSlider   one picture over the other; drag the handle (or use the arrow keys) to wipe
//                   between them. Each side keeps its own numbered boxes.
//   SideBySide      both pictures next to each other, scrolling together.
//   DiffList        the numbered differences, in step with the boxes (hover one, the other
//                   lights up).
//
// Boxes are fractions of their picture ({x, y, w, h} from 0 to 1), so two pictures of different
// sizes (an iPhone's and an Android's) each carry their own.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Columns2, SplitSquareHorizontal } from 'lucide-react';
import { cn } from '@/lib/utils';
import { Segmented } from '@/components/ui/controls';

export const DIFF = 'var(--tn-diff)';
const OK = 'var(--tn-success)';
const MUTED = 'var(--tn-faint)';

// A difference's number, in a small rounded square.
export function DiffNumber({ n, tone = 'diff', small, className }) {
  const bg = tone === 'ok' ? OK : tone === 'muted' ? MUTED : DIFF;
  return (
    <span className={cn('inline-flex shrink-0 items-center justify-center rounded-[5px] font-bold tabular-nums text-white',
      small ? 'h-4 min-w-4 px-1 text-[10px] leading-4' : 'h-5 min-w-5 px-1 text-[11px]', className)} style={{ background: bg }}>{n}</span>
  );
}

// The boxes over one picture. `hover` is the number someone points at, on either side.
// The number sits on the box's outer corner: top left on the left picture, top right on the
// right one, so both stay in view with the handle in the middle.
function Boxes({ boxes, hover, onHover, right }) {
  return boxes.map((b) => {
    const on = hover === b.n;
    const color = b.tone === 'ok' ? OK : b.tone === 'muted' ? MUTED : DIFF;
    return (
      <span key={`${b.n}-${b.x}-${b.y}`} onMouseEnter={() => onHover?.(b.n)} onMouseLeave={() => onHover?.(null)}
        className="absolute rounded-[4px] transition-[background-color,border-style] duration-150"
        style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${Math.max(b.w * 100, 0.6)}%`, height: `${Math.max(b.h * 100, 0.6)}%`,
          border: `1.5px ${on ? 'solid' : 'dashed'} ${color}`, background: on ? `color-mix(in srgb, ${color} 14%, transparent)` : 'transparent',
          margin: '-3px', padding: '3px', boxSizing: 'content-box' }}>
        <span className={cn('absolute -top-[19px]', right ? '-right-[2px]' : '-left-[2px]')}><DiffNumber n={b.n} tone={b.tone} small /></span>
      </span>
    );
  });
}

// One picture with its boxes; scales to the frame's width, keeping its shape.
function Picture({ side, boxes, hover, onHover, className, right }) {
  if (!side?.src) {
    return <div className={cn('flex aspect-[4/3] w-full items-center justify-center text-xs text-muted', className)}>No picture</div>;
  }
  return (
    <div className={cn('relative w-full', className)}>
      <img src={side.src} alt={side.alt || side.label} draggable={false} width={side.width || undefined} height={side.height || undefined}
        className="block h-auto w-full select-none" />
      <Boxes boxes={boxes || []} hover={hover} onHover={onHover} right={right} />
    </div>
  );
}

// Which picture is which, above the frame, so nothing covers the pictures themselves.
function Label({ side }) {
  if (!side?.label) return <span />;
  return (
    <span className="inline-flex min-w-0 items-center gap-1.5 text-xs font-semibold text-fg-2">
      {side.icon && <span className="inline-flex shrink-0 [&_svg]:size-3.5">{side.icon}</span>}<span className="truncate">{side.label}</span>
    </span>
  );
}

// Is this a tall picture (a phone screen)? Phones are shown narrower, so they stay readable.
export const isTall = (s) => Boolean(s?.width && s?.height && s.height / s.width > 1.4);
const ratio = (s) => (s?.width && s?.height ? s.height / s.width : 0);
/** A phone screen fits whole at `maxHeight` (narrower instead of scrolling inside the page);
 * only a very long picture, a full desktop page, scrolls in its frame. */
export const fitWidth = (sides, maxHeight) => {
  const r = Math.max(...sides.map(ratio));
  return r > 1.4 && r <= 2.6 ? Math.round(maxHeight / r) : null;
};

export function CompareSlider({ left, right, leftBoxes, rightBoxes, hover, onHover, maxHeight = 520, className, start = 50 }) {
  const [at, setAt] = useState(start);
  const frame = useRef(null);
  const dragging = useRef(false);
  const tall = isTall(left) || isTall(right);
  const fit = fitWidth([left, right], maxHeight);
  const place = useCallback((clientX) => {
    const r = frame.current?.getBoundingClientRect();
    if (!r || !r.width) return;
    setAt(Math.max(0, Math.min(100, ((clientX - r.left) / r.width) * 100)));
  }, []);
  useEffect(() => {
    const up = () => { dragging.current = false; };
    window.addEventListener('pointerup', up);
    return () => window.removeEventListener('pointerup', up);
  }, []);
  const key = (e) => {
    const step = e.shiftKey ? 10 : 2;
    if (e.key === 'ArrowLeft') { e.preventDefault(); setAt((v) => Math.max(0, v - step)); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); setAt((v) => Math.min(100, v + step)); }
    else if (e.key === 'Home') { e.preventDefault(); setAt(0); }
    else if (e.key === 'End') { e.preventDefault(); setAt(100); }
  };
  return (
    <div className={cn('relative mx-auto w-full', tall && !fit ? 'max-w-[360px]' : '', className)} style={fit ? { maxWidth: fit } : undefined}>
      <div className="mb-1.5 flex items-center justify-between gap-3"><Label side={left} /><Label side={right} /></div>
      <div ref={frame} className="relative cursor-ew-resize touch-none select-none overflow-hidden rounded-[12px] border border-line bg-sunken"
        onPointerDown={(e) => { if (e.button !== 0) return; dragging.current = true; place(e.clientX); e.currentTarget.setPointerCapture?.(e.pointerId); }}
        onPointerMove={(e) => { if (dragging.current) place(e.clientX); }}>
        <div className={cn(!fit && 'max-h-[var(--tn-cmp-h)] overflow-y-auto overflow-x-hidden')} style={fit ? undefined : { '--tn-cmp-h': `${maxHeight}px` }}>
          {/* Both pictures in one grid cell, so the frame is as tall as the taller one: the
              right picture underneath, the left one on top, cut at the handle. */}
          <div className="grid">
            <Picture side={right} boxes={rightBoxes} hover={hover} onHover={onHover} className="[grid-area:1/1] self-start" right />
            <div className="z-[1] bg-sunken [grid-area:1/1]" style={{ clipPath: `inset(0 ${100 - at}% 0 0)` }}>
              <Picture side={left} boxes={leftBoxes} hover={hover} onHover={onHover} />
            </div>
          </div>
        </div>
        <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 z-[2] w-0.5 -translate-x-1/2 bg-accent" style={{ left: `${at}%` }} />
        <button type="button" role="slider" aria-label={`Wipe between ${left?.label || 'the left picture'} and ${right?.label || 'the right picture'}`}
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(at)} onKeyDown={key}
          onPointerDown={(e) => { e.stopPropagation(); dragging.current = true; e.currentTarget.setPointerCapture?.(e.pointerId); }}
          onPointerMove={(e) => { if (dragging.current) place(e.clientX); }}
          className="absolute top-1/2 z-[3] flex size-8 -translate-x-1/2 -translate-y-1/2 cursor-ew-resize items-center justify-center rounded-full border-0 bg-accent text-on-accent outline-none focus-visible:ring-[3px] focus-visible:ring-accent-ring"
          style={{ left: `${at}%` }}>
          <ChevronLeft className="-mr-1 size-3.5" strokeWidth={2.6} aria-hidden="true" /><ChevronRight className="-ml-1 size-3.5" strokeWidth={2.6} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

// Both pictures in frames that scroll together.
export function SideBySide({ left, right, leftBoxes, rightBoxes, hover, onHover, maxHeight = 520 }) {
  const a = useRef(null);
  const b = useRef(null);
  const syncing = useRef(false);
  const sync = (from, to) => () => {
    if (syncing.current || !from.current || !to.current) return;
    syncing.current = true;
    const f = from.current;
    const ratio = f.scrollTop / Math.max(1, f.scrollHeight - f.clientHeight);
    to.current.scrollTop = ratio * (to.current.scrollHeight - to.current.clientHeight);
    requestAnimationFrame(() => { syncing.current = false; });
  };
  const tall = isTall(left) || isTall(right);
  // Two phone screens always stand next to each other, each whole; longer pictures scroll
  // together in their frames.
  const fit = fitWidth([left, right], maxHeight);
  const frame = cn('relative rounded-[12px] border border-line bg-sunken', !fit && 'overflow-y-auto');
  return (
    <div className={cn('grid gap-3', fit ? 'mx-auto w-full grid-cols-2' : '@lg:grid-cols-2', tall && !fit && 'mx-auto max-w-[680px]')}
      style={fit ? { maxWidth: fit * 2 + 12 } : undefined}>
      {[[left, leftBoxes, a, b, 'left'], [right, rightBoxes, b, a, 'right']].map(([side, boxes, mine, other, align]) => (
        <figure key={align} className="relative m-0 min-w-0">
          <div className="mb-1.5 flex"><Label side={side} /></div>
          <div ref={mine} onScroll={sync(mine, other)} className={frame} style={fit ? undefined : { maxHeight }}>
            <Picture side={side} boxes={boxes} hover={hover} onHover={onHover} right={align === 'right'} />
          </div>
        </figure>
      ))}
    </div>
  );
}

// The slider, or both pictures next to each other, with the switch between them.
export function Compare({ left, right, leftBoxes, rightBoxes, hover, onHover, maxHeight, toolbar, defaultMode = 'slider' }) {
  const [mode, setMode] = useState(defaultMode);
  return (
    <div className="flex flex-col gap-2.5">
      {/* The summary reads across the whole width; the switch sits under it, on the right. */}
      {toolbar}
      <Segmented size="sm" label="How to compare" value={mode} onChange={setMode} className="self-end"
        options={[{ value: 'slider', label: 'Slider', icon: <SplitSquareHorizontal aria-hidden="true" /> }, { value: 'side', label: 'Side by side', icon: <Columns2 aria-hidden="true" /> }]} />
      {mode === 'slider'
        ? <CompareSlider left={left} right={right} leftBoxes={leftBoxes} rightBoxes={rightBoxes} hover={hover} onHover={onHover} maxHeight={maxHeight} />
        : <SideBySide left={left} right={right} leftBoxes={leftBoxes} rightBoxes={rightBoxes} hover={hover} onHover={onHover} maxHeight={maxHeight} />}
      <p className="m-0 text-center text-[11.5px] text-faint">Drag the handle, or focus it and use the arrow keys.</p>
    </div>
  );
}

// The numbered differences. `render(d)` adds a row's own controls (a review mark, a toggle).
export function DiffList({ items, hover, onHover, render, empty }) {
  if (!items.length) return empty || null;
  return (
    <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
      {items.map((d) => (
        <li key={d.n} tabIndex={0} onMouseEnter={() => onHover?.(d.n)} onMouseLeave={() => onHover?.(null)} onFocus={() => onHover?.(d.n)} onBlur={() => onHover?.(null)}
          className={cn('flex items-start gap-3 rounded-[10px] border px-3 py-2 outline-none transition-colors duration-150',
            hover === d.n ? 'border-fg' : 'border-line', d.quiet && 'opacity-70')}>
          <DiffNumber n={d.n} tone={d.tone} className="mt-px" />
          <span className="min-w-0 flex-1 text-[13px] leading-5">
            <span className="text-fg">{d.what}</span>
            {d.sub && <span className="block text-xs text-muted">{d.sub}</span>}
          </span>
          {render?.(d)}
        </li>
      ))}
    </ol>
  );
}

// Fractions from a box in a picture's own pixels.
export const toFrac = (box, width, height) => (box && width && height
  ? { x: box.x / width, y: box.y / height, w: box.w / width, h: box.h / height } : null);
