// Visual changes: each page the tester visited, against the same page on the address it was
// compared with (the pull request's target branch, or staging).
//
// A changed page shows the two screenshots side by side (or one over the other with a slider),
// the changed regions boxed and numbered on both, how much of the page changed, and the list of
// changes: what each one is and whether the work item explains it. A person accepts the change as
// the new look or rejects it; the call is kept with the run and shown on the pull request.
// Pages that look the same, or could not be compared, are one line each.
import React, { useEffect, useRef, useState } from 'react';
import { Check, Columns2, ExternalLink, Eye, Maximize2, Monitor, Smartphone, SplitSquareHorizontal, Tablet, X, ZoomIn } from 'lucide-react';
import { reviewPage } from '../api.js';
import { ago, cn, openLink, plural } from '@/lib/utils';
import { useUserNames } from '@/lib/users';
import { Button } from '@/components/ui/button';
import { Badge, Card, Segmented, Textarea } from '@/components/ui/controls';
import { StatusMark } from '@/components/kit';

// The model's word for a change, as the badge says it.
const CHANGE_KIND = { layout: 'Layout', style: 'Style', text: 'Text', content: 'Content', added: 'Added', removed: 'Removed', image: 'Image' };

const SCREEN_ICON = { desktop: Monitor, tablet: Tablet, phone: Smartphone };
// The part of the page around every change, with room around it for context, so the changes
// read at the panel's width. Same rectangle on both sides (rows line up, as the runner matched them).
function changesCrop(regions, width, height) {
  if (!regions.length || !width || !height) return null;
  const pad = 96;
  let x0 = Math.min(...regions.map((r) => r.x)) - pad;
  let x1 = Math.max(...regions.map((r) => r.x + r.w)) + pad;
  let y0 = Math.min(...regions.map((r) => r.y)) - pad;
  let y1 = Math.max(...regions.map((r) => r.y + r.h)) + pad;
  const minW = Math.min(width, 420);   // about the width of one frame: text stays readable
  if (x1 - x0 < minW) { const c = (x0 + x1) / 2; x0 = c - minW / 2; x1 = c + minW / 2; }
  const minH = Math.min(height, (x1 - x0) * 0.45);
  if (y1 - y0 < minH) { const c = (y0 + y1) / 2; y0 = c - minH / 2; y1 = c + minH / 2; }
  x0 = Math.max(0, x0); y0 = Math.max(0, y0); x1 = Math.min(width, x1); y1 = Math.min(height, y1);
  if ((x1 - x0) * (y1 - y0) > width * height * 0.8) return null;      // nearly the whole page
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

const pct = (p) => (p == null ? '' : p > 0 && p < 0.1 ? '<0.1%' : `${p >= 10 ? Math.round(p) : Math.round(p * 10) / 10}%`);

export default function Visual({ data, me, readOnly, onChange }) {
  const [pages, setPages] = useState(data.pages);
  const [summary, setSummary] = useState(data.summary);
  useEffect(() => { setPages(data.pages); setSummary(data.summary); }, [data.pages, data.summary]);
  const s = summary?.visual || {};
  const label = summary?.compareLabel;
  const changed = pages.filter((p) => p.visual?.state === 'changed');
  const rest = pages.filter((p) => p.visual?.state !== 'changed' && p.visual?.state);
  if (!changed.length && !rest.length) return null;
  const review = async (pageId, decision, note) => {
    const res = await reviewPage(pageId, decision, note);
    if (res?.pages) setPages(res.pages);
    if (res?.summary) setSummary(res.summary);
    onChange?.();
  };
  return (
    <section className="flex flex-col gap-3" aria-label="Visual changes">
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h3 className="m-0 text-[17px] font-bold leading-6 tracking-[-0.01em]">Visual changes</h3>
        <span className="flex flex-wrap items-center gap-x-3 text-[13px] text-muted">
          {s.compared ? (
            <>
              <span>{s.changed ? `${s.changed} of ${plural(s.compared, 'page')} changed` : `${plural(s.compared, 'page')}, no changes`}{label ? ` from ${label}` : ''}</span>
              {s.rejected > 0 ? <span className="font-semibold text-danger-text">{s.rejected} rejected</span>
                : s.unexplained > 0 && <span className="font-semibold text-danger-text">{s.unexplained} not explained</span>}
            </>
          ) : <span>Nothing to compare with</span>}
        </span>
      </div>
      {changed.map((p) => <ChangedPage key={p.id} page={p} me={me} readOnly={readOnly} onReview={review} />)}
      {rest.length > 0 && (
        <ul className="m-0 list-none divide-y divide-line overflow-hidden rounded-[14px] border border-line p-0">
          {rest.map((p) => {
            const same = p.visual.state === 'same';
            const Icon = SCREEN_ICON[p.screen] || Monitor;
            return (
              <li key={p.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-[13px]">
                <StatusMark tone={same ? 'success' : 'neutral'} size={16} />
                <span className="min-w-0 flex-1 truncate"><span className="font-mono text-xs text-fg">{p.path}</span>{p.title && <span className="ml-2 text-muted">{p.title}</span>}</span>
                <span className="flex items-center gap-1.5 text-xs text-muted"><Icon className="size-3.5" aria-hidden="true" />{p.screen}</span>
                <span className="text-xs text-muted">
                  {same ? `Same as ${p.compareLabel || label || 'before'}` : p.visual.note || (p.visual.state === 'no_compare' ? 'No address to compare with' : 'Not compared')}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function ChangedPage({ page, me, readOnly, onReview }) {
  const [mode, setMode] = useState('side');
  const crop = changesCrop(page.visual.regions || [], page.width, Math.min(page.height || 0, page.compareHeight || page.height || 0));
  const [zoom, setZoom] = useState(Boolean(crop));
  const [hover, setHover] = useState(null);
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const names = useUserNames(page.review?.by ? [page.review.by] : []);
  const changes = page.triage?.changes || [];
  const byN = Object.fromEntries(changes.map((c) => [c.n, c]));
  const regions = page.visual.regions || [];
  const unexplained = changes.filter((c) => !c.expected).length;
  const Icon = SCREEN_ICON[page.screen] || Monitor;
  const act = async (decision, text) => {
    setBusy(decision);
    try { await onReview(page.id, decision, text); setRejecting(false); setNote(''); setError(null); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const reviewed = page.review;
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        {/* The page's name keeps its room: the figure and the switches go to a second line. */}
        <div className="min-w-[240px] flex-1">
          <div className="flex min-w-0 items-center gap-2">
            <span className="truncate text-[15px] font-semibold">{page.title || page.path}</span>
          </div>
          <div className="mt-px flex flex-wrap items-center gap-x-3 text-xs text-muted">
            <a href={page.url} onClick={(e) => openLink(e, page.url)} className="inline-flex min-w-0 items-center gap-1 font-mono text-muted hover:text-fg">
              <span className="truncate">{page.path}</span><ExternalLink className="size-3 shrink-0" aria-hidden="true" />
            </a>
            <span className="inline-flex items-center gap-1 whitespace-nowrap"><Icon className="size-3.5" aria-hidden="true" />{page.screen}, {page.width} px wide</span>
          </div>
        </div>
        <span className={cn('text-[22px] font-extrabold leading-7 tabular-nums tracking-[-0.02em]', unexplained ? 'text-danger-text' : 'text-fg')} title="Share of the page that changed">
          {pct(page.visual.percent)}<span className="ml-1 text-xs font-semibold text-muted">changed</span>
        </span>
        <span className="flex flex-wrap gap-2">
          {crop && (
            <Segmented size="sm" label="How much of the page" value={zoom ? 'changes' : 'page'} onChange={(v) => setZoom(v === 'changes')}
              options={[{ value: 'changes', label: 'Changes', icon: <ZoomIn aria-hidden="true" /> }, { value: 'page', label: 'Whole page', icon: <Maximize2 aria-hidden="true" /> }]} />
          )}
          <Segmented size="sm" label="How to compare" value={mode} onChange={setMode}
            options={[{ value: 'side', label: 'Side by side', icon: <Columns2 aria-hidden="true" /> }, { value: 'slider', label: 'Slider', icon: <SplitSquareHorizontal aria-hidden="true" /> }]} />
        </span>
      </div>

      <div className="border-t border-line px-4 py-3.5">
        {mode === 'side'
          ? <SideBySide page={page} regions={regions} hover={hover} onHover={setHover} byN={byN} crop={zoom ? crop : null} />
          : <Slider page={page} regions={regions} hover={hover} byN={byN} crop={zoom ? crop : null} />}
      </div>

      {regions.length > 0 && (
        <div className="flex flex-col gap-2 border-t border-line px-4 py-3.5">
          {page.triage?.summary && <p className="m-0 text-[13px] leading-5 text-fg-2">{page.triage.summary}</p>}
          <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
            {regions.map((r) => {
              const c = byN[r.n];
              return (
                <li key={r.n} onMouseEnter={() => setHover(r.n)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(r.n)} tabIndex={0}
                  className={cn('flex items-start gap-3 rounded-[10px] border px-3 py-2 outline-none transition-colors duration-150', hover === r.n ? 'border-fg' : 'border-line')}>
                  <RegionNumber n={r.n} expected={c?.expected} />
                  <span className="min-w-0 flex-1 text-[13px] leading-5">
                    <span className="text-fg">{c?.what || (r.side === 'baseline' ? 'Something here is gone.' : 'This area changed.')}</span>
                    {c?.why && <span className="block text-xs text-muted">{c.why}</span>}
                  </span>
                  {c && (c.expected
                    ? <Badge tone="success" size="sm"><Check aria-hidden="true" />Explained</Badge>
                    : <Badge tone="danger" size="sm">Not explained</Badge>)}
                  {c?.kind && <Badge tone="outline" size="sm" className="hidden @md:inline-flex">{CHANGE_KIND[c.kind] || c.kind}</Badge>}
                </li>
              );
            })}
          </ol>
        </div>
      )}

      <div className="flex flex-col gap-3 border-t border-line px-4 py-3">
        {error && <p className="m-0 text-xs text-danger-text">{error}</p>}
        {reviewed ? (
          <div className="flex flex-wrap items-center justify-between gap-3 text-[13px] text-fg-2">
            <span className="flex items-center gap-2">
              <StatusMark tone={reviewed.decision === 'accepted' ? 'success' : 'danger'} size={16} />
              <span>
                <strong className="font-semibold text-fg">{reviewed.decision === 'accepted' ? 'Accepted as the new look' : 'Rejected'}</strong>
                {' '}by {reviewed.by === me ? 'you' : names[reviewed.by] || 'a teammate'} {ago(reviewed.at)}
                {reviewed.note && <>: {reviewed.note}</>}
              </span>
            </span>
            {!readOnly && <Button variant="subtle" size="sm" loading={busy === 'clear'} onClick={() => act('clear')}>Undo</Button>}
          </div>
        ) : rejecting ? (
          <div className="flex flex-col gap-2">
            <Textarea rows={2} value={note} autoFocus onChange={(e) => setNote(e.target.value)} placeholder="What looks wrong, for the developer" aria-label="What looks wrong" />
            <div className="flex justify-end gap-2">
              <Button variant="subtle" size="sm" onClick={() => setRejecting(false)}>Cancel</Button>
              <Button size="sm" loading={busy === 'rejected'} onClick={() => act('rejected', note.trim() || null)}>Reject the change</Button>
            </div>
          </div>
        ) : !readOnly && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-[13px] text-muted">
              {!page.triage ? 'TestNinja could not review this change. Is this the intended look?'
                : unexplained ? `${unexplained} ${unexplained === 1 ? 'change is' : 'changes are'} not in the work item. Is this the intended look?`
                  : 'Every change is explained by the work item.'}
            </span>
            <span className="flex gap-2">
              <Button size="sm" onClick={() => setRejecting(true)}><X aria-hidden="true" />Reject</Button>
              <Button size="sm" variant={unexplained ? 'secondary' : 'primary'} loading={busy === 'accepted'} onClick={() => act('accepted')}><Check aria-hidden="true" />Accept as the new look</Button>
            </span>
          </div>
        )}
      </div>
    </Card>
  );
}

function RegionNumber({ n, expected, small }) {
  return (
    <span className={cn('flex shrink-0 items-center justify-center rounded-md font-bold tabular-nums text-white', small ? 'h-4 min-w-4 px-1 text-[10px]' : 'mt-px size-5 text-[11px]')}
      style={{ background: expected === true ? 'var(--tn-success)' : 'var(--tn-diff)' }}>{n}</span>
  );
}

// One screenshot with its regions boxed. Coordinates are in the screenshot's own pixels.
function Shot({ src, width, height, regions, side, hover, byN, alt, crop }) {
  if (!src) return <div className="flex aspect-[16/10] items-center justify-center rounded-lg border border-dashed border-line text-xs text-muted">No screenshot</div>;
  // With a crop, the image is scaled so the cropped part fills the frame; boxes follow.
  const c = crop ? { ...crop, h: Math.min(crop.h, Math.max(1, height - crop.y)) } : { x: 0, y: 0, w: width, h: height };
  return (
    <div className="relative overflow-hidden" style={crop ? { aspectRatio: `${c.w} / ${c.h}` } : undefined}>
      <img src={src} alt={alt} loading={crop ? 'eager' : 'lazy'} draggable={false} width={width} height={height}
        className={crop ? 'absolute block h-auto max-w-none' : 'block h-auto w-full'}
        style={crop ? { width: `${(100 * width) / c.w}%`, left: `${(-100 * c.x) / c.w}%`, top: `${(-100 * c.y) / c.h}%` } : undefined} />
      {regions.filter((r) => r.side === side).map((r) => {
        const on = hover === r.n;
        const ok = byN[r.n]?.expected === true;
        const color = ok ? 'var(--tn-success)' : 'var(--tn-diff)';
        return (
          <span key={r.n} aria-hidden="true" className="absolute rounded-[3px] transition-[box-shadow] duration-150"
            style={{ left: `${(100 * (r.x - 2 - c.x)) / c.w}%`, top: `${(100 * (r.y - 2 - c.y)) / c.h}%`, width: `${(100 * (r.w + 4)) / c.w}%`, height: `${(100 * (r.h + 4)) / c.h}%`,
              border: `2px solid ${color}`, background: on ? `color-mix(in srgb, ${color} 22%, transparent)` : `color-mix(in srgb, ${color} 10%, transparent)` }}>
            <span className="absolute -left-[2px] -top-[18px]"><RegionNumber n={r.n} expected={byN[r.n]?.expected} small /></span>
          </span>
        );
      })}
    </div>
  );
}

// Both screenshots in frames that scroll together, so a long page can be read side by side.
function SideBySide({ page, regions, hover, byN, crop }) {
  const left = useRef(null);
  const right = useRef(null);
  const syncing = useRef(false);
  const sync = (from, to) => () => {
    if (syncing.current || !from.current || !to.current) return;
    syncing.current = true;
    to.current.scrollTop = from.current.scrollTop;
    requestAnimationFrame(() => { syncing.current = false; });
  };
  const frame = 'max-h-[420px] overflow-y-auto rounded-lg border border-line bg-sunken';
  return (
    <div className="grid gap-3 @lg:grid-cols-2">
      <figure className="m-0 flex min-w-0 flex-col gap-1.5">
        <figcaption className="flex items-center justify-between text-xs font-semibold text-muted">
          <span>Baseline{page.compareLabel ? `: ${page.compareLabel}` : ''}</span>
          {page.compareImageUrl && <a href={page.compareImageUrl} onClick={(e) => openLink(e, page.compareImageUrl)} className="inline-flex items-center gap-1 font-medium text-muted hover:text-fg"><Eye className="size-3" aria-hidden="true" />Full size</a>}
        </figcaption>
        <div ref={left} onScroll={sync(left, right)} className={frame}>
          <Shot src={page.compareImageUrl} width={page.width} height={page.compareHeight || page.height} regions={regions} side="baseline" hover={hover} byN={byN} crop={crop} alt={`${page.path} on ${page.compareLabel || 'the compared address'}`} />
        </div>
      </figure>
      <figure className="m-0 flex min-w-0 flex-col gap-1.5">
        <figcaption className="flex items-center justify-between text-xs font-semibold text-muted">
          <span>This change</span>
          {page.imageUrl && <a href={page.imageUrl} onClick={(e) => openLink(e, page.imageUrl)} className="inline-flex items-center gap-1 font-medium text-muted hover:text-fg"><Eye className="size-3" aria-hidden="true" />Full size</a>}
        </figcaption>
        <div ref={right} onScroll={sync(right, left)} className={frame}>
          <Shot src={page.imageUrl} width={page.width} height={page.height} regions={regions} side="captured" hover={hover} byN={byN} crop={crop} alt={`${page.path} in this change`} />
        </div>
      </figure>
    </div>
  );
}

// The new screenshot over the baseline; drag the handle to wipe between them.
function Slider({ page, regions, hover, byN, crop }) {
  const [at, setAt] = useState(50);
  return (
    <div className="flex flex-col gap-2">
      <div className="max-h-[460px] overflow-y-auto rounded-lg border border-line bg-sunken">
        <div className="relative select-none">
          <Shot src={page.compareImageUrl} width={page.width} height={page.compareHeight || page.height} regions={regions} side="baseline" hover={hover} byN={byN} crop={crop} alt="Baseline" />
          <div className="absolute inset-0" style={{ clipPath: `inset(0 0 0 ${at}%)` }}>
            <Shot src={page.imageUrl} width={page.width} height={page.height} regions={regions} side="captured" hover={hover} byN={byN} crop={crop} alt="This change" />
          </div>
          <span className="pointer-events-none absolute inset-y-0 w-0.5 bg-fg" style={{ left: `${at}%` }} aria-hidden="true" />
        </div>
      </div>
      <div className="flex items-center gap-3 text-xs text-muted">
        <span className="shrink-0">Baseline{page.compareLabel ? ` (${page.compareLabel})` : ''}</span>
        <input type="range" min="0" max="100" value={at} onChange={(e) => setAt(Number(e.target.value))} aria-label="Wipe between the baseline and this change" className="min-w-0 flex-1 accent-[var(--tn-accent)]" />
        <span className="shrink-0">This change</span>
      </div>
    </div>
  );
}
