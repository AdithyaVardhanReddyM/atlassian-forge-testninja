// What the app did while it was tested, under the results: console messages, every network
// request (with its headers and bodies on demand), web vitals per page, the tester's step log,
// what the phones' apps logged, and what was left untested. Each tile says the headline; opening
// it shows the full list. Times jump the recording to that moment.
import React, { useEffect, useMemo, useState } from 'react';
import { Activity, EyeOff, Footprints, Smartphone, Terminal, Wifi } from 'lucide-react';
import { getLive, getRequest } from '../api.js';
import { Segmented } from '@/components/ui/controls';
import { StatusMark, TONE_TEXT } from '@/components/kit';
import { clock, cn, plural } from '@/lib/utils';
import RichText, { shortUrl } from '../RichText.jsx';
import { CodeBlock, Headers, statusTone } from './ApiEvidence.jsx';
import { StepList } from './LiveRun.jsx';

const size = (n) => (n == null ? '' : n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(1)} MB`);
const failedReq = (r) => (r.status || 0) >= 400 || (!r.status && (r.error || r.ms != null));
// Web vitals and Google's thresholds for good and poor.
const VITALS = [
  { key: 'lcp', label: 'Largest paint', good: 2500, poor: 4000, fmt: (v) => `${(v / 1000).toFixed(1)} s` },
  { key: 'fcp', label: 'First paint', good: 1800, poor: 3000, fmt: (v) => `${(v / 1000).toFixed(1)} s` },
  { key: 'cls', label: 'Layout shift', good: 0.1, poor: 0.25, fmt: (v) => v.toFixed(2) },
  { key: 'inp', label: 'Response to input', good: 200, poor: 500, fmt: (v) => `${Math.round(v)} ms` },
  { key: 'ttfb', label: 'Server response', good: 800, poor: 1800, fmt: (v) => `${Math.round(v)} ms` },
];
const vitalTone = (v, x) => (v == null ? 'neutral' : v <= x.good ? 'success' : v <= x.poor ? 'warning' : 'danger');

export default function Logs({ run, ev, web = true, phones = [], onSeek, screenOf }) {
  const network = ev.network || [];
  const console_ = ev.console || [];
  const vitals = ev.vitals || [];
  const errors = console_.length ? console_.filter((m) => m.level === 'error' || m.level === 'uncaught') : (ev.consoleErrors || []);
  const failed = network.length ? network.filter(failedReq) : (ev.failedRequests || []);
  const notTested = ev.notTested || [];
  const problems = ev.appProblems || [];
  const crashes = problems.filter((x) => x.kind === 'crash');
  const worst = useMemo(() => {
    const lcps = vitals.map((v) => v.lcp).filter((v) => v != null);
    return lcps.length ? Math.max(...lcps) : null;
  }, [vitals]);
  const [tab, setTab] = useState(null);
  const tiles = [
    ...(web ? [
      { key: 'console', Icon: Terminal, n: errors.length, label: errors.length === 1 ? 'console error' : 'console errors', tone: errors.length ? 'danger' : 'success',
        sub: errors.length ? errors[0].text : console_.length ? `${plural(console_.length, 'message')}, no errors` : 'None during the run' },
      { key: 'network', Icon: Wifi, n: failed.length, label: failed.length === 1 ? 'failed request' : 'failed requests', tone: failed.length ? 'danger' : 'success',
        sub: failed.length ? `${failed[0].status || 'no answer'} ${shortUrl(failed[0].url, 40)}` : network.length ? `All ${network.length} requests succeeded` : 'Every request succeeded' },
    ] : []),
    ...(vitals.length ? [{ key: 'vitals', Icon: Activity, n: worst != null ? `${(worst / 1000).toFixed(1)} s` : '–', label: 'slowest page',
      tone: vitalTone(worst, VITALS[0]), sub: `Web vitals for ${plural(new Set(vitals.map((v) => v.url)).size, 'page')}` }] : []),
    ...(phones.length ? [{ key: 'app', Icon: Smartphone, n: crashes.length || problems.length,
      label: crashes.length ? (crashes.length === 1 ? 'app crash' : 'app crashes') : problems.length === 1 ? 'app error logged' : 'app errors logged',
      tone: crashes.length ? 'danger' : problems.length ? 'warning' : 'success', sub: problems.length ? problems[0].text : 'The app logged no crashes or errors' }] : []),
    { key: 'steps', Icon: Footprints, n: run.browserActions || '', label: 'steps', tone: 'neutral', sub: 'What the tester did, step by step' },
    { key: 'skipped', Icon: EyeOff, n: notTested.length, label: 'not tested', tone: 'neutral', sub: notTested.length ? notTested[0].why : 'Everything in scope was exercised' },
  ];
  return (
    <div className="flex flex-col gap-3">
      <div className="mt-2 flex items-baseline justify-between gap-3">
        <h3 className="m-0 text-[17px] font-bold leading-6 tracking-[-0.01em]">Evidence</h3>
      </div>
      <div className="grid gap-2.5 @lg:grid-cols-2 @3xl:grid-cols-3">
        {tiles.map((t) => (
          <button key={t.key} type="button" aria-expanded={tab === t.key} onClick={() => setTab(tab === t.key ? null : t.key)}
            className={cn('flex min-w-0 items-center gap-3 rounded-[14px] border bg-surface px-4 py-3.5 text-left transition-colors duration-150 hover:bg-muted-bg',
              tab === t.key ? 'border-fg' : 'border-line')}>
            <t.Icon className={cn('size-[22px] shrink-0', t.tone === 'neutral' ? 'text-muted' : TONE_TEXT[t.tone])} strokeWidth={1.8} aria-hidden="true" />
            <span className="flex min-w-0 flex-col">
              <span className="text-[13px] font-semibold"><span className={t.tone === 'neutral' ? undefined : TONE_TEXT[t.tone]}>{t.n}</span> {t.label}</span>
              <span className="truncate text-xs text-muted">{t.sub}</span>
            </span>
          </button>
        ))}
      </div>
      {tab && (
        <div className="overflow-hidden rounded-[14px] border border-line">
          {tab === 'console' && <ConsoleLog messages={console_.length ? console_ : errors.map((e) => ({ level: e.kind === 'uncaught' ? 'uncaught' : 'error', text: e.text }))} onSeek={onSeek} />}
          {tab === 'network' && <NetworkLog run={run} rows={network.length ? network : failed} full={network.length > 0} onSeek={onSeek} />}
          {tab === 'vitals' && <Vitals vitals={vitals} />}
          {tab === 'steps' && <AgentLog run={run} onSeek={onSeek} screenOf={screenOf} />}
          {tab === 'app' && (problems.length
            ? <ul className="m-0 list-none divide-y divide-line p-0">{problems.map((x, i) => (
              <li key={i} className="flex gap-3 px-4 py-2.5 font-mono text-xs leading-5"><span className="shrink-0 font-semibold text-danger-text">{x.kind === 'crash' ? 'Crash' : 'Error'}</span><span className="min-w-0 break-words text-fg-2">{x.text}</span></li>))}</ul>
            : <Empty>The app logged no crashes or errors during the run.</Empty>)}
          {tab === 'skipped' && (notTested.length
            ? <ul className="m-0 list-none divide-y divide-line p-0">{notTested.map((n, i) => <li key={i} className="px-4 py-2.5 text-[13px] leading-5"><RichText text={`**${n.what}**: ${n.why}`} /></li>)}</ul>
            : <Empty>Everything in scope was exercised.</Empty>)}
        </div>
      )}
    </div>
  );
}

function Empty({ children }) {
  return <p className="m-0 flex items-center gap-2 px-4 py-3 text-[13px] text-fg-2"><StatusMark tone="success" size={15} />{children}</p>;
}

function Time({ at, screen, onSeek }) {
  if (at == null) return <span className="w-10 shrink-0" />;
  return onSeek
    ? <button type="button" onClick={() => onSeek({ at, screen })} className="w-10 shrink-0 border-0 bg-transparent p-0 text-left font-mono text-[11px] text-link hover:underline">{clock(at)}</button>
    : <span className="w-10 shrink-0 font-mono text-[11px] text-muted">{clock(at)}</span>;
}

const LEVEL = { error: ['Error', 'text-danger-text'], uncaught: ['Uncaught', 'text-danger-text'], warn: ['Warning', 'text-warning-text'], info: ['Info', 'text-muted'], log: ['Log', 'text-muted'], debug: ['Debug', 'text-muted'] };

function ConsoleLog({ messages, onSeek }) {
  const [level, setLevel] = useState(messages.some((m) => m.level === 'error' || m.level === 'uncaught') ? 'errors' : 'all');
  const shown = messages.filter((m) => level === 'all' || (level === 'errors' ? ['error', 'uncaught'].includes(m.level) : m.level === 'warn'));
  return (
    <div>
      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
        <span className="text-[13px] text-muted">{plural(messages.length, 'message')} in the browser console</span>
        <Segmented size="sm" label="Which messages" value={level} onChange={setLevel}
          options={[{ value: 'all', label: 'All' }, { value: 'errors', label: 'Errors' }, { value: 'warnings', label: 'Warnings' }]} />
      </div>
      {shown.length === 0 ? <Empty>No {level === 'all' ? 'messages' : level} during the run.</Empty> : (
        <ul className="m-0 max-h-[360px] list-none divide-y divide-line overflow-auto p-0">
          {shown.map((m, i) => {
            const [word, tone] = LEVEL[m.level] || LEVEL.log;
            return (
              <li key={i} className="flex gap-3 px-4 py-2 text-xs leading-5">
                <Time at={m.at} screen={m.screen} onSeek={onSeek} />
                <span className={cn('w-[62px] shrink-0 font-semibold', tone)}>{word}</span>
                {m.position != null && <span className="w-5 shrink-0 text-muted" title={`During criterion ${m.position}`}>#{m.position}</span>}
                <span className="min-w-0 whitespace-pre-wrap break-words font-mono text-fg-2">{m.text}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function NetworkLog({ run, rows, full, onSeek }) {
  const [filter, setFilter] = useState(rows.some(failedReq) ? 'failed' : 'api');
  const [open, setOpen] = useState(null);
  const shown = rows.filter((r) => filter === 'all' || (filter === 'failed' ? failedReq(r) : r.api));
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-2.5">
        <span className="text-[13px] text-muted">{full ? `${plural(rows.length, 'request')} while testing` : 'Failed requests'}</span>
        {full && <Segmented size="sm" label="Which requests" value={filter} onChange={setFilter}
          options={[{ value: 'failed', label: 'Failed' }, { value: 'api', label: 'API calls' }, { value: 'all', label: 'All' }]} />}
      </div>
      {shown.length === 0 ? <Empty>{filter === 'failed' ? 'Every request succeeded.' : 'No requests of this kind.'}</Empty> : (
        <div className="max-h-[420px] overflow-auto">
          <table className="w-full table-fixed border-collapse text-xs">
            <thead className="sticky top-0 bg-surface text-left text-[11px] uppercase tracking-[0.04em] text-muted">
              <tr className="border-b border-line">
                <th className="w-[72px] px-4 py-2 font-semibold">Time</th><th className="py-2 font-semibold">Request</th>
                <th className="w-[64px] px-2 py-2 font-semibold">Status</th><th className="hidden w-[78px] px-2 py-2 font-semibold @xl:table-cell">Type</th>
                <th className="w-[72px] px-2 py-2 text-right font-semibold">Duration</th><th className="hidden w-[80px] px-4 py-2 text-right font-semibold @xl:table-cell">Size</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r, i) => {
                const key = r.i ?? i;
                return (
                  <React.Fragment key={key}>
                    <tr onClick={() => r.detail && setOpen(open === key ? null : key)} className={cn('border-b border-line', r.detail && 'cursor-pointer hover:bg-muted-bg', open === key && 'bg-muted-bg')}>
                      <td className="px-4 py-1.5 align-top" onClick={(e) => e.stopPropagation()}><Time at={r.at} screen={r.screen} onSeek={onSeek} /></td>
                      <td className="py-1.5 align-top font-mono"><div className="truncate" title={r.url}><span className="font-semibold text-fg-2">{r.method}</span> {shortUrl(r.url, 120)}</div></td>
                      <td className={cn('px-2 py-1.5 align-top font-mono font-semibold', statusTone(r.status))}>{r.status || 'failed'}</td>
                      <td className="hidden px-2 py-1.5 align-top text-muted @xl:table-cell">{r.type}</td>
                      <td className="px-2 py-1.5 text-right align-top font-mono text-muted">{r.ms != null ? `${r.ms} ms` : ''}</td>
                      <td className="hidden px-4 py-1.5 text-right align-top font-mono text-muted @xl:table-cell">{size(r.size)}</td>
                    </tr>
                    {open === key && <tr><td colSpan={6} className="border-b border-line bg-surface p-0"><RequestDetail runId={run.id} index={r.i} /></td></tr>}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function RequestDetail({ runId, index }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    getRequest(runId, index).then((res) => setData(res.request)).catch((e) => setError(e.message));
  }, [runId, index]);
  if (error) return <p className="m-0 px-4 py-3 text-[13px] text-danger-text">{error}</p>;
  if (!data) return <p className="m-0 px-4 py-3 text-[13px] text-muted">Loading…</p>;
  return (
    <div className="grid gap-3 px-4 py-3 @2xl:grid-cols-2">
      <p className="m-0 break-all font-mono text-[12px] text-fg @2xl:col-span-2"><strong>{data.method}</strong> {data.url}</p>
      {data.error && <p className="m-0 text-[13px] text-danger-text @2xl:col-span-2">{data.error}</p>}
      <div className="flex min-w-0 flex-col gap-3"><Headers label="Request headers" headers={data.reqHeaders} /><CodeBlock label="Request body" text={data.reqBody} /></div>
      <div className="flex min-w-0 flex-col gap-3"><Headers label="Response headers" headers={data.resHeaders} /><CodeBlock label="Response body" text={data.resBody} /></div>
    </div>
  );
}

function Vitals({ vitals }) {
  const pages = useMemo(() => {
    const by = new Map();
    for (const v of vitals) by.set(`${v.screen || ''} ${v.url}`, v);
    return [...by.values()];
  }, [vitals]);
  return (
    <div className="overflow-auto">
      <table className="w-full table-fixed border-collapse text-xs">
        <thead className="text-left text-[11px] uppercase tracking-[0.04em] text-muted">
          <tr className="border-b border-line"><th className="px-4 py-2 font-semibold">Page</th>{VITALS.map((x) => <th key={x.key} className="w-[92px] px-2 py-2 text-right font-semibold">{x.label}</th>)}</tr>
        </thead>
        <tbody>
          {pages.map((v, i) => (
            <tr key={i} className="border-b border-line last:border-b-0">
              <td className="px-4 py-2 font-mono"><div className="truncate" title={v.url}>{shortUrl(v.url, 80)}</div></td>
              {VITALS.map((x) => <td key={x.key} className={cn('px-2 py-2 text-right font-mono font-semibold', TONE_TEXT[vitalTone(v[x.key], x)])}>{v[x.key] != null ? x.fmt(v[x.key]) : ''}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="m-0 border-t border-line px-4 py-2 text-xs text-muted">Measured in the test browser. Green is good by Google’s Core Web Vitals, amber needs work, red is poor.</p>
    </div>
  );
}

function AgentLog({ run, onSeek, screenOf }) {
  const [steps, setSteps] = useState(null);
  useEffect(() => {
    getLive(run.id, 0).then((res) => setSteps(res.steps || [])).catch(() => setSteps([]));
  }, [run.id]);
  if (!steps) return <p className="m-0 px-4 py-3 text-[13px] text-muted">Loading the steps…</p>;
  if (!steps.length) return <p className="m-0 px-4 py-3 text-[13px] text-muted">This run kept no step log.</p>;
  return <StepList steps={steps} results={run.results} onSeek={onSeek} screenOf={screenOf} className="max-h-[460px] px-4 py-3" />;
}
