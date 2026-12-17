// UI review and localization on a run's results (backend reviews.py, runner review.py): what a
// careful look at each page the tester visited found beyond the criteria.
//
// UI review: typos, placeholder text, text cut off or sticking out, overlapping or misaligned
// elements, broken links and images, sideways scrolling. Localization (a run in another language
// or from another country): text left untranslated, mixed languages, prices and formats from
// another country, right-to-left layout.
//
// One page at a time: its picture with the findings boxed and numbered, and the list beside it.
// Each finding is also a problem on the app map, so it can be filed as a Jira bug or dismissed
// here, and a later run that sees it again counts it there.
import React, { useMemo, useState } from 'react';
import { Bug, Check, ExternalLink, Languages, RotateCcw, ScanEye, X } from 'lucide-react';
import { problemBug, updateProblem } from '../api.js';
import { cn, openLink, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Input, Segmented } from '@/components/ui/controls';
import { DIFF, DiffNumber } from '@/components/compare';
import { Message } from '@/components/kit';
import { Flag, placeIn, splitSlot } from '@/components/places';

const SEVERITY = { high: 'text-danger-text', medium: 'text-warning-text', low: 'text-muted' };
const SEVERITY_LABEL = { high: 'High', medium: 'Medium', low: 'Low' };
const SCREEN_LABEL = { desktop: 'Desktop', tablet: 'Tablet', phone: 'Phone', firefox: 'Firefox', edge: 'Edge' };

export default function Review({ data, category, placeInfo, issueKey, readOnly, onChange }) {
  const pages = useMemo(() => (data?.pages || []).filter((p) => (category === 'l10n' ? p.l10n : p.ui))
    .map((p) => ({ ...p, findings: p.findings.filter((f) => f.category === category) })), [data, category]);
  const [pick, setPick] = useState(0);
  const [states, setStates] = useState({});
  if (!pages.length) return null;
  const stateOf = (f) => states[f.problemId] || { state: f.state, bugKey: f.bugKey };
  const open = pages.reduce((n, p) => n + p.findings.filter((f) => stateOf(f).state !== 'dismissed').length, 0);
  const page = pages[Math.min(pick, pages.length - 1)];
  const title = category === 'l10n' ? 'Localization' : 'UI review';
  const Icon = category === 'l10n' ? Languages : ScanEye;
  const where = (p) => {
    const { screen, place } = splitSlot(p.screen || '');
    const pl = place ? placeIn(placeInfo, place) : null;
    return { screen: SCREEN_LABEL[screen] || screen, place: pl };
  };
  const label = (p) => {
    const w = where(p);
    // The flag already says the place; the screen is named only when pages differ by it.
    const screens = new Set(pages.map((x) => splitSlot(x.screen || '').screen));
    return `${p.path || '/'}${screens.size > 1 ? ` · ${w.screen}` : ''}`;
  };
  return (
    <section className="flex flex-col gap-3" aria-label={title}>
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h3 className="m-0 inline-flex items-center gap-2 text-[17px] font-bold leading-6 tracking-[-0.01em]"><Icon className="size-4 text-muted" aria-hidden="true" />{title}</h3>
        <span className="text-[13px] text-muted">
          {plural(pages.length, 'page')} looked over
          {open > 0 ? <>, <strong className="font-semibold text-danger-text">{plural(open, 'problem')}</strong></> : ', nothing to fix'}
        </span>
      </div>
      <Card className="overflow-hidden">
        {pages.length > 1 && (
          <div className="overflow-x-auto border-b border-line px-4 py-2.5">
            <Segmented size="sm" value={String(Math.min(pick, pages.length - 1))} onChange={(v) => setPick(Number(v))} label="Pages"
              options={pages.map((p, i) => ({ value: String(i), label: <span className="inline-flex items-center gap-1.5">{where(p).place && <Flag country={where(p).place.country} />}<span className="max-w-[180px] truncate font-mono">{label(p)}</span>{p.findings.length > 0 && <span className="text-danger-text">{p.findings.length}</span>}</span> }))} />
          </div>
        )}
        <PageView key={page.id} page={page} where={where(page)} category={category} issueKey={issueKey} readOnly={readOnly}
          stateOf={stateOf} onState={(id, s) => { setStates((cur) => ({ ...cur, [id]: s })); onChange?.(); }} />
      </Card>
    </section>
  );
}

function PageView({ page, where, category, issueKey, readOnly, stateOf, onState }) {
  const [hover, setHover] = useState(null);
  const boxes = page.findings.filter((f) => f.box && stateOf(f).state !== 'dismissed');
  return (
    <div className="grid gap-0 @3xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <div className="flex flex-col gap-2 border-b border-line p-4 @3xl:border-b-0 @3xl:border-r">
        <div className="flex min-w-0 items-center gap-2 text-xs text-fg-2">
          {where.place && <span className="inline-flex shrink-0 items-center gap-1 font-semibold"><Flag country={where.place.country} />{where.place.name}</span>}
          <span className="shrink-0 font-semibold">{where.screen}</span>
          {page.locale && category === 'l10n' && <Badge tone="outline" size="sm">{page.locale}</Badge>}
          <a href={page.url} onClick={(e) => openLink(e, page.url)} className="ml-auto inline-flex min-w-0 items-center gap-1 truncate font-mono text-muted hover:text-fg">
            <span className="truncate">{page.path || page.url}</span><ExternalLink className="size-3 shrink-0" aria-hidden="true" />
          </a>
        </div>
        {page.imageUrl ? (
          <div className="max-h-[460px] overflow-y-auto rounded-[10px] border border-line bg-sunken">
            <div className="relative">
              <img src={page.imageUrl} alt={`${page.title || page.path}: the page TestNinja reviewed`} width={page.width || undefined} height={page.height || undefined}
                className="block h-auto w-full select-none" draggable={false} />
              {boxes.map((f) => {
                const on = hover === f.n;
                return (
                  <span key={f.n} onMouseEnter={() => setHover(f.n)} onMouseLeave={() => setHover(null)} className="absolute rounded-[4px]"
                    style={{ left: `${f.box.x * 100}%`, top: `${f.box.y * 100}%`, width: `${Math.max(f.box.w * 100, 0.8)}%`, height: `${Math.max(f.box.h * 100, 0.8)}%`,
                      border: `1.5px ${on ? 'solid' : 'dashed'} ${DIFF}`, background: on ? `color-mix(in srgb, ${DIFF} 12%, transparent)` : 'transparent',
                      margin: '-3px', padding: '3px', boxSizing: 'content-box' }}>
                    <span className="absolute -left-[2px] -top-[19px]"><DiffNumber n={f.n} small /></span>
                  </span>
                );
              })}
            </div>
          </div>
        ) : <div className="flex aspect-[16/10] items-center justify-center rounded-[10px] border border-line text-xs text-muted">No picture</div>}
        {page.summary && <p className="m-0 text-[13px] leading-5 text-muted">{page.summary}</p>}
      </div>
      <div className="flex flex-col gap-2 p-4">
        {page.findings.length === 0 ? (
          <p className="m-0 flex items-center gap-2 text-[13px] text-fg-2"><Check className="size-4 text-success-text" aria-hidden="true" />
            {category === 'l10n' ? 'Everything here reads right for this place.' : 'Nothing to fix on this page.'}
          </p>
        ) : (
          <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
            {page.findings.map((f) => (
              <Finding key={`${f.n}-${f.kind}`} f={f} st={stateOf(f)} hover={hover === f.n} onHover={setHover} issueKey={issueKey} readOnly={readOnly} onState={onState} />
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}

function Finding({ f, st, hover, onHover, issueKey, readOnly, onState }) {
  const [filing, setFiling] = useState(false);
  const [project, setProject] = useState((issueKey || '').split('-')[0] || '');
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const dismissed = st.state === 'dismissed';
  const act = async (what, fn) => {
    setBusy(what);
    try { await fn(); setError(null); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  return (
    <li tabIndex={0} onMouseEnter={() => onHover(f.n)} onMouseLeave={() => onHover(null)} onFocus={() => onHover(f.n)} onBlur={() => onHover(null)}
      className={cn('flex flex-col gap-1.5 rounded-[10px] border px-3 py-2 outline-none transition-colors duration-150', hover ? 'border-fg' : 'border-line', dismissed && 'opacity-60')}>
      <div className="flex items-start gap-2.5">
        <DiffNumber n={f.n} className="mt-px" />
        <span className="min-w-0 flex-1 text-[13px] leading-5">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="text-xs font-semibold text-fg-2">{f.label}</span>
            <span className={cn('text-[11px] font-semibold', SEVERITY[f.severity])}>{SEVERITY_LABEL[f.severity]}</span>
            {st.bugKey && <Badge tone="information" size="sm">{st.bugKey}</Badge>}
            {dismissed && <Badge tone="outline" size="sm">Dismissed</Badge>}
          </span>
          <span className={cn('block text-fg', dismissed && 'line-through decoration-faint')}>{f.what}</span>
          {f.quote && <span className="mt-0.5 block break-words font-mono text-xs text-fg-2">“{f.quote}”</span>}
          {f.fix && <span className="mt-0.5 block text-xs text-muted">Fix: {f.fix}</span>}
        </span>
      </div>
      {error && <Message tone="danger" onClose={() => setError(null)}>{error}</Message>}
      {!readOnly && f.problemId && !st.bugKey && (
        filing ? (
          <div className="flex items-center gap-2 pl-[30px]">
            <Input value={project} onChange={(e) => setProject(e.target.value)} placeholder="KAN" aria-label="Jira project" className="h-8 w-24" autoFocus />
            <Button size="sm" variant="primary" loading={busy === 'bug'} disabled={!project.trim()}
              onClick={() => act('bug', async () => { const r = await problemBug(f.problemId, project.trim().toUpperCase()); onState(f.problemId, { state: 'filed', bugKey: r.key }); setFiling(false); })}>
              <Bug aria-hidden="true" />File
            </Button>
            <Button size="sm" variant="subtle" onClick={() => setFiling(false)}><X aria-hidden="true" />Cancel</Button>
          </div>
        ) : (
          <div className="flex items-center gap-1 pl-[26px]">
            {!dismissed && <Button size="sm" variant="subtle" onClick={() => setFiling(true)}><Bug aria-hidden="true" />File a bug</Button>}
            {dismissed ? (
              <Button size="sm" variant="subtle" loading={busy === 'open'} onClick={() => act('open', async () => { await updateProblem(f.problemId, 'open'); onState(f.problemId, { state: 'open' }); })}>
                <RotateCcw aria-hidden="true" />Undo
              </Button>
            ) : (
              <Button size="sm" variant="subtle" loading={busy === 'dismissed'} onClick={() => act('dismissed', async () => { await updateProblem(f.problemId, 'dismissed'); onState(f.problemId, { state: 'dismissed' }); })}>
                <X aria-hidden="true" />Dismiss
              </Button>
            )}
          </div>
        )
      )}
    </li>
  );
}
