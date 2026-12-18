// Why a check failed: TestNinja's root cause analysis, inside a failed or unverified criterion.
//
//   cause tags     the category (App bug, API error, Test issue, Environment, Changed on purpose,
//                  Flaky) and the kind of error, with how this check went in its recent runs
//   the key error  the one line that matters, then what went wrong and the suggested fix
//   timeline       the real events of this check (steps, console errors, failed requests,
//                  checks); the root cause and its effects are marked; times open the recording
//   code           the lines of the pull request's diff it points at
//
// The analysis arrives a few seconds after the run ends (analysis.py); until then a quiet
// placeholder shows.
import React, { useState } from 'react';
import { view } from '@forge/bridge';
import { ChevronDown, ChevronRight, Code2, Eye, FileCode2, GitMerge, Globe, History, MousePointerClick, RotateCw, Search, Terminal, ThumbsDown, ThumbsUp, Wrench } from 'lucide-react';
import { analysisFeedback, getAnalysis, refreshAnalysis } from '../api.js';
import { clock, cn, openLink } from '@/lib/utils';
import RichText from '../RichText.jsx';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/controls';
import { Skeleton, StatusMark } from '@/components/kit';
import { ResultStrip } from '@/components/charts';

// Category: its word, and the tone of its tag.
export const CATEGORY = {
  app_bug: { label: 'App bug', tone: 'danger' },
  api_error: { label: 'API error', tone: 'danger' },
  test_issue: { label: 'Test issue', tone: 'discovery' },
  environment: { label: 'Environment', tone: 'warning' },
  intended_change: { label: 'Intended change', tone: 'information' },
  flaky: { label: 'Flaky', tone: 'warning' },
};
const KIND_ICON = { note: Eye, action: MousePointerClick, console: Terminal, request: Globe, check: Code2, api: Globe, result: null, page: Globe };

export default function Analysis({ r, runId, pending, canAct, onSeek }) {
  const [a, setA] = useState(r.analysis || null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  React.useEffect(() => { if (r.analysis) setA(r.analysis); }, [r.analysis]);

  // A long analysis finishes in the background: look for it every few seconds, up to two minutes.
  const again = async () => {
    setBusy(true);
    setError(null);
    try {
      let res = await refreshAnalysis(runId, r.position);
      const until = Date.now() + 120000;
      while (!res.analysis && res.pending && Date.now() < until) {
        await new Promise((ok) => { setTimeout(ok, 4000); });
        const got = await getAnalysis(runId, r.position, res.since);
        res = got.analysis ? got : res;
      }
      if (res.analysis) setA(res.analysis);
      else setError('TestNinja could not work out a cause this time. Try again in a moment.');
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  if (!a) {
    if (!pending && !busy) {
      return canAct ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-line px-3.5 py-2.5 text-[13px] text-fg-2">
          <span className="flex items-center gap-2"><Search className="size-4 text-muted" aria-hidden="true" />{error || 'No failure analysis for this check yet.'}</span>
          <Button size="sm" loading={busy} onClick={again}>Find the cause</Button>
        </div>
      ) : null;
    }
    return (
      <div className="flex flex-col gap-2.5 rounded-[10px] border border-line px-3.5 py-3" aria-live="polite">
        <span className="flex items-center gap-2 text-xs font-bold text-fg-2"><Search className="size-3.5" aria-hidden="true" />Working out why this failed…</span>
        <Skeleton className="h-3.5 w-4/5" /><Skeleton className="h-3.5 w-3/5" />
      </div>
    );
  }
  const cat = CATEGORY[a.category] || CATEGORY.app_bug;
  const trend = a.trend || { results: [], failed: 0, runs: 0 };
  return (
    <section aria-label="Failure analysis" className="flex flex-col gap-3 rounded-[12px] border border-line px-3.5 py-3">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
        <span className="flex items-center gap-1.5 text-xs font-bold leading-4 text-fg-2"><Search className="size-3.5" aria-hidden="true" />Failure analysis</span>
        <span className="flex items-center gap-2 text-xs text-muted">
          {a.confidence && <span>{a.confidence === 'high' ? 'High' : a.confidence === 'low' ? 'Low' : 'Medium'} confidence</span>}
          {canAct && (
            <Button variant="subtle" size="sm" className="-mr-2 h-7 px-2" loading={busy} onClick={again} title="Work out the cause again">
              {!busy && <RotateCw aria-hidden="true" />}Again
            </Button>
          )}
        </span>
      </div>

      {/* The cause in a line: category, kind of error, and this check's recent results. */}
      <div className="flex flex-col gap-2.5 rounded-[10px] border border-danger-line px-3.5 py-3">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
          <span className="flex flex-wrap items-center gap-1.5">
            <Badge tone={cat.tone} size="sm">{cat.label}</Badge>
            {a.errorType && <><ChevronRight className="size-3 text-faint" aria-hidden="true" /><Badge tone="outline" size="sm">{a.errorType}</Badge></>}
            {a.newInPr && <Badge tone="warning" size="sm">New in this pull request</Badge>}
          </span>
          {trend.runs > 1 && (
            <span className="flex items-center gap-2 text-xs text-muted" title="This check in its recent runs, oldest first; the tall bar is this run">
              Failed in {trend.failed} of the last {trend.runs} runs<ResultStrip results={trend.results} />
            </span>
          )}
        </div>
        {a.headline && <RichText text={a.headline} className="text-[13px] font-semibold leading-5 text-danger-text" />}
        {a.explanation && <RichText text={a.explanation} className="text-[13px] leading-5 text-fg-2" />}
        {a.fix && (
          <div className="flex items-start gap-2 text-[13px] leading-5 text-fg">
            <Wrench className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden="true" />
            <span><strong className="font-semibold">Suggested fix: </strong><RichText text={a.fix} className="inline [&_p]:inline" /></span>
          </div>
        )}
      </div>

      {a.seenBefore && <SeenBefore seen={a.seenBefore} />}
      {a.events?.length > 0 && <Timeline events={a.events} onSeek={onSeek} screen={r.screen} />}
      {a.code?.lines?.length > 0 && <CodeCut code={a.code} />}

      {canAct && <Helpful runId={runId} position={r.position} initial={a.helpful} />}
    </section>
  );
}

// The same failure earlier on this site, and what fixed it then (analysis.seen_before): the pull
// request whose run first passed the check afterwards, with the files it changed.
function SeenBefore({ seen }) {
  const [site, setSite] = useState('');
  React.useEffect(() => {
    view.getContext().then((c) => setSite((c?.siteUrl || '').replace(/\/$/, ''))).catch(() => {});
  }, []);
  const fix = seen.fixedBy;
  const when = new Date(seen.at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
  const item = seen.sameItem ? 'on this work item' : 'on';
  return (
    <div className="flex flex-col gap-2 rounded-[10px] border border-line px-3.5 py-3">
      <span className="flex items-center gap-1.5 text-xs font-bold leading-4 text-fg-2"><History className="size-3.5" aria-hidden="true" />Seen before</span>
      <p className="m-0 text-[13px] leading-5 text-fg-2">
        The same failure happened {item}{' '}
        {!seen.sameItem && (
          <a href={site ? `${site}/browse/${seen.issueKey}` : '#'} onClick={(e) => openLink(e, site ? `${site}/browse/${seen.issueKey}` : null)} className="font-semibold">{seen.issueKey}</a>
        )}
        {' '}on {when}{seen.times > 1 ? `, ${seen.times} times` : ''}{seen.criterion && !seen.sameItem ? `: “${seen.criterion}”` : '.'}
      </p>
      {fix ? (
        <div className="flex flex-col gap-1.5 text-[13px] leading-5">
          <span className="flex flex-wrap items-center gap-1.5 text-fg">
            <GitMerge className="size-3.5 text-success-text" aria-hidden="true" />
            Fixed {fix.number ? (
              <>by <a href={fix.url || '#'} onClick={(e) => openLink(e, fix.url)} className="font-semibold">pull request #{fix.number}</a>{fix.title ? `, “${fix.title}”` : ''}</>
            ) : <>in commit <code className="font-mono text-xs">{fix.commit}</code></>}
          </span>
          {fix.files?.length > 0 && (
            <span className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted">It changed</span>
              {fix.files.map((f) => <Badge key={f} tone="outline" size="sm" className="font-mono font-normal">{f.split('/').slice(-2).join('/')}</Badge>)}
            </span>
          )}
        </div>
      ) : <span className="text-[13px] text-muted">It was not fixed then either.</span>}
    </div>
  );
}

// The check's events in order. Long lists show what led up to the cause; the rest opens on request.
function Timeline({ events, onSeek, screen }) {
  const causeAt = events.findIndex((e) => e.role === 'cause');
  const important = events.map((e, i) => e.role || e.kind === 'console' || e.kind === 'request' || (causeAt >= 0 && i >= causeAt - 2 && i <= causeAt));
  const [all, setAll] = useState(events.length <= 6);
  const shown = all ? events : events.filter((_, i) => important[i]);
  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-3">
        <span className="text-xs font-bold leading-4 text-fg-2">Event timeline</span>
        {!all && events.length > shown.length && (
          <Button variant="link" size="sm" className="text-xs" onClick={() => setAll(true)}>Show all {events.length} events</Button>
        )}
      </div>
      <ol className="m-0 flex list-none flex-col p-0">
        {shown.map((e, i) => <Event key={e.id} e={e} last={i === shown.length - 1} onSeek={onSeek} screen={screen} />)}
      </ol>
    </div>
  );
}

function Event({ e, last, onSeek, screen }) {
  const [open, setOpen] = useState(e.role === 'cause' && Boolean(e.detail));
  const Icon = KIND_ICON[e.kind];
  const tone = e.role === 'cause' ? 'danger' : e.role === 'effect' ? 'warning' : null;
  return (
    <li className="grid grid-cols-[20px_minmax(0,1fr)] gap-x-2.5">
      <span className="flex flex-col items-center">
        {tone ? <StatusMark tone={tone} size={18} className="mt-px" />
          : (
            <span className="mt-px flex size-[18px] items-center justify-center rounded-full border border-line-strong text-muted [&_svg]:size-2.5">
              {Icon ? <Icon aria-hidden="true" /> : null}
            </span>
          )}
        {!last && <span className="my-1 w-px flex-1 bg-line" aria-hidden="true" />}
      </span>
      <div className={cn('min-w-0', !last && 'pb-3')}>
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-0.5">
          <span className="min-w-0 flex-1 text-[13px] leading-5">
            <span className={cn(tone ? 'font-semibold text-fg' : 'text-fg-2', e.kind === 'console' && 'font-mono text-xs')}>{e.title}</span>
            {e.role === 'cause' && <Badge tone="danger" size="sm" className="ml-2 align-[1px]">Root cause</Badge>}
            {e.role === 'effect' && <Badge tone="warning" size="sm" className="ml-2 align-[1px]">Effect</Badge>}
          </span>
          <span className="flex shrink-0 items-center gap-2 text-xs">
            {e.at != null && onSeek && (
              <button type="button" onClick={() => onSeek({ at: e.at, screen })} title="Watch this moment"
                className="border-0 bg-transparent p-0 font-mono text-muted hover:text-fg hover:underline">{clock(e.at)}</button>
            )}
            {e.detail && (
              <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
                className="inline-flex items-center gap-0.5 border-0 bg-transparent p-0 font-medium text-link hover:underline">
                {open ? 'Hide' : 'Show'}<ChevronDown className={cn('size-3 transition-transform', open && 'rotate-180')} aria-hidden="true" />
              </button>
            )}
          </span>
        </div>
        {open && e.detail && (
          <pre className="m-0 mt-1.5 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-sunken px-3 py-2 font-mono text-[11.5px] leading-[18px] text-fg-2">{e.detail}</pre>
        )}
      </div>
    </li>
  );
}

// The lines of the diff the analysis points at; the line it names is marked at the edge.
function CodeCut({ code }) {
  return (
    <div className="overflow-hidden rounded-[10px] border border-line">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5 border-b border-line px-3 py-2">
        <span className="flex min-w-0 items-center gap-1.5 font-mono text-xs text-fg"><FileCode2 className="size-3.5 shrink-0 text-muted" aria-hidden="true" /><span className="truncate">{code.file}</span></span>
        {code.why && <span className="text-xs text-muted">{code.why}</span>}
      </div>
      <pre className="m-0 overflow-x-auto bg-sunken py-1.5 font-mono text-[12px] leading-5 [font-variant-ligatures:none]">
        {code.lines.map((l, i) => (
          <div key={i} className={cn('flex border-l-2 pr-3', l.focus ? 'border-danger font-semibold text-fg' : 'border-transparent text-fg-2')}>
            <span className="w-10 shrink-0 select-none pr-2 text-right text-faint">{l.n ?? ''}</span>
            <span className={cn('w-4 shrink-0 select-none', l.mark === 'added' ? 'text-success-text' : l.mark === 'removed' ? 'text-danger-text' : 'text-faint')}>
              {l.mark === 'added' ? '+' : l.mark === 'removed' ? '−' : ' '}
            </span>
            <span className={cn('whitespace-pre', l.mark === 'removed' && 'text-muted line-through decoration-faint')}>{l.text}</span>
          </div>
        ))}
      </pre>
    </div>
  );
}

function Helpful({ runId, position, initial }) {
  const [value, setValue] = useState(initial ?? null);
  const send = async (v) => {
    setValue(v);
    try { await analysisFeedback(runId, position, v); } catch { setValue(initial ?? null); }
  };
  return (
    <div className="flex items-center gap-2 text-xs text-muted">
      {value == null ? 'Was this helpful?' : value ? 'Thanks. Marked as helpful.' : 'Thanks. TestNinja will use this to improve.'}
      <span className="flex gap-1">
        <Button variant="subtle" size="icon-sm" className={cn('size-7', value === true && 'bg-muted-bg text-fg')} aria-pressed={value === true} aria-label="Helpful" onClick={() => send(true)}><ThumbsUp /></Button>
        <Button variant="subtle" size="icon-sm" className={cn('size-7', value === false && 'bg-muted-bg text-fg')} aria-pressed={value === false} aria-label="Not helpful" onClick={() => send(false)}><ThumbsDown /></Button>
      </span>
    </div>
  );
}
