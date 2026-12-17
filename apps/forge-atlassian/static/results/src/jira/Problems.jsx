// Problems the explorers found, pinned to the screens they were on (backend appmap.py): crashes,
// page errors, failed requests, broken links, accessibility issues, slow screens, and what the
// explorer saw itself (cut-off text, a control that does nothing, wrong data).
//
// Each one can be filed as a Jira bug (with what TestNinja saw, how it got there and the screen's
// picture), handed to a coding agent as a prompt, or dismissed. The same problem found again is
// one row, seen once more.
import React, { useState } from 'react';
import {
  Accessibility, AlertTriangle, Bot, Bug, CircleSlash, ExternalLink, FileWarning, Gauge, ImageOff, Link2Off, MousePointerClick, RotateCcw, ServerCrash, Type, Zap,
} from 'lucide-react';
import { problemBug, problemPrompt, updateProblem } from '../api.js';
import { ago, cn, openLink, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Field, Input } from '@/components/ui/controls';
import { ScreenLogo } from '@/components/brands';
import { copyText, Message } from '@/components/kit';

export const KIND_ICON = {
  crash: Zap, error: FileWarning, request: ServerCrash, broken_link: Link2Off, a11y: Accessibility,
  visual: ImageOff, slow: Gauge, behaviour: MousePointerClick, content: Type,
};
const SEVERITY = {
  high: { label: 'High', tone: 'danger', text: 'text-danger-text' },
  medium: { label: 'Medium', tone: 'warning', text: 'text-warning-text' },
  low: { label: 'Low', tone: 'neutral', text: 'text-muted' },
};

export function SeverityMark({ severity, className }) {
  const s = SEVERITY[severity] || SEVERITY.medium;
  return <AlertTriangle className={cn('size-4 shrink-0', s.text, className)} aria-label={`${s.label} severity`} />;
}

export function ProblemList({ problems, onChange, site, project, showScreen, onSelectScreen, empty }) {
  if (!problems.length) {
    return empty || <p className="m-0 px-4 py-8 text-center text-[13px] text-muted">No open problems here.</p>;
  }
  return (
    <ul className="m-0 flex list-none flex-col gap-2 p-0">
      {problems.map((p) => <Problem key={p.id} p={p} onChange={onChange} site={site} project={project} showScreen={showScreen} onSelectScreen={onSelectScreen} />)}
    </ul>
  );
}

function Problem({ p, onChange, site, project, showScreen, onSelectScreen }) {
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState(null);           // null, 'bug'
  const [key, setKey] = useState(project || '');
  const [busy, setBusy] = useState(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState(null);
  const Icon = KIND_ICON[p.kind] || AlertTriangle;
  const sev = SEVERITY[p.severity] || SEVERITY.medium;
  const siteBase = (site || '').replace(/\/$/, '');
  const dismissed = p.state === 'dismissed';
  const act = async (fn, what) => {
    setBusy(what);
    try { await fn(); setError(null); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const copyPrompt = () => act(async () => {
    const r = await problemPrompt(p.id);
    setCopied(await copyText(r.prompt));
    setTimeout(() => setCopied(false), 1800);
  }, 'prompt');
  const file = () => act(async () => {
    const r = await problemBug(p.id, key.trim().toUpperCase());
    onChange?.({ ...p, state: 'filed', bugKey: r.key });
    setMode(null);
  }, 'bug');
  const setState = (state) => act(async () => {
    const r = await updateProblem(p.id, state);
    onChange?.(r.problem || { ...p, state });
  }, state);
  return (
    <li className={cn('rounded-[12px] border border-line bg-surface', dismissed && 'opacity-70')}>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        className="flex w-full items-start gap-2.5 rounded-[12px] border-0 bg-transparent px-3 py-2.5 text-left hover:bg-muted-bg">
        <SeverityMark severity={p.severity} className="mt-0.5" />
        <span className="min-w-0 flex-1">
          <span className="line-clamp-2 text-[13px] font-semibold leading-[18px] text-fg">{p.title}</span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted">
            <span className="inline-flex items-center gap-1"><Icon className="size-3.5" aria-hidden="true" />{p.kindLabel}</span>
            {showScreen && <span>on <span className="font-mono">{p.path}</span></span>}
            {p.seen > 1 && <span>Seen {p.seen} times</span>}
            {p.device && <span className="inline-flex items-center gap-1">{['ios', 'android'].includes(p.platform) && <ScreenLogo screen={p.platform} className="size-3" />}{p.device}</span>}
            <span>{ago(p.lastSeenAt)}</span>
          </span>
        </span>
        {p.state === 'filed' && p.bugKey && <Badge tone="information" size="sm">{p.bugKey}</Badge>}
        {dismissed && <Badge tone="outline" size="sm">Dismissed</Badge>}
        <span className={cn('shrink-0 text-[11px] font-semibold', sev.text)}>{sev.label}</span>
      </button>
      {open && (
        <div className="flex flex-col gap-3 border-0 border-t border-solid border-line px-3 pb-3 pt-2.5">
          {p.detail && <p className="m-0 whitespace-pre-wrap break-words text-[13px] leading-5 text-fg-2">{p.detail}</p>}
          <Facts p={p} />
          {p.imageUrl && (
            <a href={p.imageUrl} onClick={(e) => openLink(e, p.imageUrl)} className="block overflow-hidden rounded-[10px] border border-line bg-sunken">
              <img src={p.imageUrl} alt={`The screen when TestNinja saw: ${p.title}`} className="block max-h-[260px] w-full object-contain object-top" loading="lazy" />
            </a>
          )}
          {p.evidence?.steps?.length > 0 && (
            <div className="flex flex-col gap-0.5">
              <span className="text-xs font-semibold text-muted">How the explorer got there</span>
              <ol className="m-0 flex list-decimal flex-col gap-0.5 pl-5 text-xs leading-[18px] text-fg-2">
                {p.evidence.steps.map((s, i) => <li key={i}>{s}</li>)}
              </ol>
            </div>
          )}
          {error && <Message tone="danger" onClose={() => setError(null)}>{error}</Message>}
          {mode === 'bug' ? (
            <div className="flex flex-col gap-2">
              <Field label="Jira project"><Input value={key} onChange={(e) => setKey(e.target.value)} placeholder="KAN" autoFocus /></Field>
              <span className="flex justify-end gap-2">
                <Button variant="subtle" size="sm" onClick={() => setMode(null)}>Cancel</Button>
                <Button variant="primary" size="sm" loading={busy === 'bug'} disabled={!key.trim()} onClick={file}><Bug aria-hidden="true" />File the bug</Button>
              </span>
            </div>
          ) : (
            <span className="flex flex-wrap gap-2">
              {p.state === 'filed' && p.bugKey ? (
                <Button size="sm" onClick={(e) => openLink(e, `${siteBase}/browse/${p.bugKey}`)}>Open {p.bugKey}<ExternalLink aria-hidden="true" /></Button>
              ) : (
                <Button size="sm" variant="secondary" onClick={() => setMode('bug')}><Bug aria-hidden="true" />File a bug</Button>
              )}
              <Button size="sm" loading={busy === 'prompt'} onClick={copyPrompt} title="A prompt for Claude Code, Cursor, Rovo Dev or another coding agent">{busy !== 'prompt' && <Bot aria-hidden="true" />}{copied ? 'Copied' : 'Copy prompt for a coding agent'}</Button>
              {onSelectScreen && showScreen && <Button size="sm" variant="subtle" onClick={() => onSelectScreen(p.path)}>Show the screen</Button>}
              {dismissed
                ? <Button size="sm" variant="subtle" loading={busy === 'open'} onClick={() => setState('open')}><RotateCcw aria-hidden="true" />Reopen</Button>
                : p.state !== 'filed' && <Button size="sm" variant="subtle" loading={busy === 'dismissed'} onClick={() => setState('dismissed')}><CircleSlash aria-hidden="true" />Dismiss</Button>}
            </span>
          )}
        </div>
      )}
    </li>
  );
}

function Facts({ p }) {
  const ev = p.evidence || {};
  const rows = [];
  if (ev.url) rows.push(['Request', <span className="break-all font-mono text-[12px]">{ev.method || 'GET'} {ev.url} <span className="font-semibold text-danger-text">{ev.status}</span></span>]);
  if (ev.console && ev.console !== p.detail) rows.push(['Console', <span className="break-words font-mono text-[12px]">{String(ev.console).slice(0, 600)}</span>]);
  if (ev.rule) rows.push(['Rule', <span><span className="font-mono text-[12px]">{ev.rule}</span>{ev.helpUrl && <> <a href={ev.helpUrl} onClick={(e) => openLink(e, ev.helpUrl)} className="text-link hover:underline">How to fix</a></>}</span>]);
  if (ev.elements?.length) rows.push(['Elements', <span className="break-all font-mono text-[12px]">{ev.elements.slice(0, 4).join(', ')}</span>]);
  if (ev.seconds) rows.push(['Main content after', `${ev.seconds} s`]);
  if (!rows.length) return null;
  return (
    <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
      {rows.map(([k, v]) => (
        <React.Fragment key={k}>
          <dt className="text-muted">{k}</dt>
          <dd className="m-0 text-fg-2">{v}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}

// How many problems, by severity, in a few words.
export function problemWords(counts) {
  const c = counts || {};
  const total = (c.high || 0) + (c.medium || 0) + (c.low || 0);
  if (!total) return 'No open problems';
  return `${plural(total, 'open problem')}${c.high ? `, ${c.high} high` : ''}`;
}
