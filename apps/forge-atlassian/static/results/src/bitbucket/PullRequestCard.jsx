// TestNinja in the Bitbucket pull request's sidebar (the Bitbucket app's
// bitbucket:repoPullRequestCard): what the merge check says, the Jira work item and its
// Confluence pages, the run on the current commit with each criterion, the recording, who
// approved, and Approve, Request changes and Test again right here. Bitbucket and Jira share
// Atlassian accounts, so the Jira site's approval rules apply (backend bbcard.py).
//
// The sidebar is narrow (about 300 px), so everything stacks in one column.
import React, { useCallback, useEffect, useState } from 'react';
import { ArrowUpRight, BookOpen, Check, Play, RotateCw, X } from 'lucide-react';
import { cardReview, cardRerun, getPullRequestCard } from '../api.js';
import { ScreenLogo } from '@/components/brands';
import { Flag } from '@/components/places';
import { Button } from '@/components/ui/button';
import { Badge, Input, Textarea } from '@/components/ui/controls';
import { Message, Skeleton, StatusMark, STATUS } from '@/components/kit';
import { ago, cn, openLink, plural } from '@/lib/utils';

const ORDER = { failed: 0, could_not_verify: 1, pending: 2, not_tested: 3, overridden: 4, passed: 5 };
const SCREEN_NAME = { desktop: 'Desktop', tablet: 'Tablet', phone: 'Phone', firefox: 'Firefox', edge: 'Edge', safari: 'Safari', android: 'Android', ios: 'iPhone' };

export default function PullRequestCard({ context }) {
  const ext = context?.extension || {};
  const target = { repository: ext.repository?.uuid, pullRequest: ext.pullRequest?.id };
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [mode, setMode] = useState(null);      // 'approved' | 'changes_requested' | 'rerun'
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  const [all, setAll] = useState(false);

  const load = useCallback(() => getPullRequestCard(target).then((d) => { setData(d); setError(null); }).catch((e) => setError(e.message)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [target.repository, target.pullRequest]);
  useEffect(() => { load(); }, [load]);
  // A new pull request is unseen for the few seconds before TestNinja's webhook arrives; keep
  // asking then too, so the card turns into the running test without a page reload.
  const active = (data?.run && ['queued', 'running'].includes(data.run.state))
    || data?.state === 'unseen';
  useEffect(() => {
    if (!active) return undefined;
    const t = setInterval(load, 6000);
    return () => clearInterval(t);
  }, [active, load]);

  const act = async () => {
    setBusy(true);
    setNote(null);
    try {
      const next = mode === 'rerun' ? await cardRerun({ ...target, instructions: text }) : await cardReview({ ...target, decision: mode, reason: text });
      setData(next);
      if (next.reply) setNote(next.reply);
      setMode(null);
      setText('');
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (!data && !error) return <div className="flex flex-col gap-2 p-1"><Skeleton className="h-5 w-32" /><Skeleton className="h-16" /></div>;
  if (!data) return <Message tone="danger" title="TestNinja could not load">{error}</Message>;
  if (data.state !== 'ok') {
    return (
      <div className="flex flex-col gap-2 text-fg">
        <Header status={null} />
        <p className="m-0 text-[13px] leading-5 text-fg-2">{data.message}</p>
      </div>
    );
  }
  const run = data.run;
  const results = [...data.results].sort((a, b) => (ORDER[a.status] ?? 9) - (ORDER[b.status] ?? 9) || a.position - b.position);
  const shown = all ? results : results.slice(0, 5);
  const finished = run && run.state === 'finished';
  const open = data.pr.state === 'open';
  const approvedBy = (data.approvers || []).map((a) => a.name || 'A teammate');
  const needReason = mode === 'changes_requested' || (mode === 'approved' && run && (run.counts.failed || run.counts.unverified));

  return (
    <div className="flex flex-col gap-3 text-fg">
      <Header status={data.status} passes={data.passes} />

      {data.item && (
        <div className="flex flex-col gap-1">
          <a href={data.item.url || '#'} onClick={(e) => openLink(e, data.item.url)} className="text-[13px] font-semibold leading-5">
            {data.item.key}<span className="font-normal text-fg-2"> {data.item.summary}</span>
          </a>
          {data.item.links.map((l) => (
            <a key={l.url} href={l.url} onClick={(e) => openLink(e, l.url)} className="flex min-w-0 items-center gap-1.5 text-xs text-link">
              <BookOpen className="size-3.5 shrink-0" aria-hidden="true" /><span className="truncate">{l.title}</span>
            </a>
          ))}
        </div>
      )}

      {!run && <p className="m-0 text-[13px] leading-5 text-fg-2">{data.pr.previewNote ? stripMarkdown(data.pr.previewNote) : 'TestNinja tests this commit as soon as its preview is ready.'}</p>}

      {run && (
        <section className="flex flex-col gap-2 rounded-xl border border-line p-3">
          <div className="flex items-start gap-2">
            <StatusMark tone={toneOfRun(run)} size={18} className="mt-px" />
            <div className="min-w-0 flex-1">
              <p className="m-0 text-[13px] font-semibold leading-5">{runLine(run)}</p>
              <p className="m-0 text-xs text-muted">Commit <span className="font-mono">{(data.pr.commit || '').slice(0, 7)}</span>, {ago(run.createdAt)}</p>
            </div>
          </div>
          {run.error && <p className="m-0 text-xs text-danger-text">{run.error}</p>}
          <div className="flex flex-wrap gap-1">
            {run.screens.map((s) => (
              <span key={s} className="inline-flex h-5 items-center gap-1 rounded-full border border-line px-1.5 text-[11px] font-semibold text-fg-2"><ScreenLogo screen={s} className="size-3" />{SCREEN_NAME[s] || s}</span>
            ))}
            {run.places.map((p) => (
              <span key={p} className="inline-flex h-5 items-center gap-1 rounded-full border border-line px-1.5 text-[11px] font-semibold uppercase text-fg-2"><Flag country={p.length === 2 ? p : null} className="text-[12px]" />{p.length === 2 ? p : 'Proxy'}</span>
            ))}
          </div>
          {results.length > 0 && (
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
              {shown.map((r) => (
                <li key={`${r.position}-${r.screen}-${r.place || ''}`} className="flex gap-2 text-[13px] leading-[18px]">
                  <StatusMark tone={STATUS[r.status]?.tone || 'neutral'} size={14} className="mt-0.5 shrink-0" label={STATUS[r.status]?.label} />
                  <div className="min-w-0 flex-1">
                    <span className={cn('line-clamp-2', r.status === 'passed' && 'text-fg-2')}>
                      {r.place && run.places.length > 1 && <span title={`Tested from ${r.place.toUpperCase()}`}><Flag country={r.place.length === 2 ? r.place : null} className="mr-1 text-[12px]" /></span>}
                      {r.criterion}
                    </span>
                    {r.status === 'failed' && r.observed && <span className="mt-0.5 line-clamp-3 text-xs text-muted">Saw: {stripMarkdown(r.observed)}</span>}
                    {r.status === 'failed' && r.mainStatus === 'failed' && <span className="block text-xs text-muted">Fails on the target branch too</span>}
                    {r.watch && r.status !== 'passed' && <a href={r.watch} onClick={(e) => openLink(e, r.watch)} className="text-xs text-link">Watch this step</a>}
                  </div>
                </li>
              ))}
            </ul>
          )}
          {results.length > 5 && (
            <Button variant="link" size="sm" className="self-start text-xs" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${results.length}`}</Button>
          )}
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {run.live && <a href={run.live} onClick={(e) => openLink(e, run.live)} className="inline-flex items-center gap-1 text-xs font-medium text-link"><Play className="size-3.5" aria-hidden="true" />Watch it live</a>}
            {run.watch && <a href={run.watch} onClick={(e) => openLink(e, run.watch)} className="inline-flex items-center gap-1 text-xs font-medium text-link"><Play className="size-3.5" aria-hidden="true" />Recording</a>}
            {data.jiraPanel && <a href={data.jiraPanel} onClick={(e) => openLink(e, data.jiraPanel)} className="inline-flex items-center gap-1 text-xs font-medium text-link">Full results in Jira<ArrowUpRight className="size-3.5" aria-hidden="true" /></a>}
          </div>
        </section>
      )}

      {data.approval && (
        <p className="m-0 text-[13px] leading-5 text-fg-2">
          {data.approval.decision === 'approved'
            ? <><Check className="mr-1 inline size-3.5 text-success-text" aria-hidden="true" />Approved by {approvedBy.join(', ') || 'a teammate'}</>
            : <><X className="mr-1 inline size-3.5 text-danger-text" aria-hidden="true" />{data.approval.name || 'A teammate'} asked for changes</>}
          {data.approval.reason && <span className="mt-0.5 block text-xs text-muted">“{data.approval.reason}”</span>}
        </p>
      )}
      {!data.approval && data.approvalsRequired > 1 && approvedBy.length > 0 && (
        <p className="m-0 text-xs text-muted">{approvedBy.length} of {data.approvalsRequired} approvals: {approvedBy.join(', ')}</p>
      )}

      {!data.approval && data.staleApproval && (
        <p className="m-0 text-xs leading-[18px] text-muted">
          {data.staleApproval.name || 'Someone'} approved commit <span className="font-mono">{data.staleApproval.commit.slice(0, 7)}</span> {ago(data.staleApproval.at)}. New commits were pushed since, so this one needs its own approval.
        </p>
      )}
      {note && <Message tone="information" onClose={() => setNote(null)}>{note}</Message>}
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      {open && mode && (
        <div className="flex flex-col gap-2">
          {mode === 'rerun'
            ? <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Optional: on a phone, from Germany…" aria-label="Instructions for the tester" autoFocus />
            : <Textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} autoFocus aria-label={mode === 'approved' ? 'Why approve anyway' : 'What needs to change'}
              placeholder={mode === 'approved' ? (needReason ? 'Something did not pass. Say why you approve anyway.' : 'Optional note') : 'What needs to change?'} />}
          <div className="flex gap-2">
            <Button size="sm" variant={mode === 'changes_requested' ? 'secondary' : 'primary'} loading={busy} disabled={needReason && !text.trim()} onClick={act}>
              {mode === 'rerun' ? 'Start the run' : mode === 'approved' ? 'Approve commit' : 'Request changes'}
            </Button>
            <Button size="sm" variant="subtle" onClick={() => { setMode(null); setText(''); }}>Cancel</Button>
          </div>
        </div>
      )}
      {open && !mode && (
        <div className="flex flex-wrap gap-2">
          {finished && !data.passes && data.you.mayApprove && <Button size="sm" variant="primary" onClick={() => setMode('approved')}><Check aria-hidden="true" />Approve</Button>}
          {finished && <Button size="sm" onClick={() => setMode('changes_requested')}>Request changes</Button>}
          {!active && <Button size="sm" variant="subtle" onClick={() => setMode('rerun')}><RotateCw aria-hidden="true" />Test again</Button>}
        </div>
      )}
      {open && finished && !data.passes && !data.you.mayApprove && (
        <p className="m-0 text-xs text-muted">You opened this pull request, so someone else approves it.</p>
      )}
    </div>
  );
}

// Bitbucket already titles the section "TestNinja", so the card starts with where the merge
// stands.
function Header({ status, passes }) {
  if (!status) return null;
  return (
    <div className="flex items-center gap-2">
      <Badge tone={passes ? 'success' : /changes|failed|did not/i.test(status) ? 'danger' : 'neutral'} size="sm" className="max-w-full truncate" title={status}>{passes ? 'Ready to merge' : status}</Badge>
    </div>
  );
}

function toneOfRun(run) {
  if (['queued', 'running'].includes(run.state)) return 'information';
  if (run.state === 'error') return 'danger';
  if (run.counts.failed) return 'danger';
  if (run.counts.unverified) return 'warning';
  return run.counts.passed ? 'success' : 'neutral';
}

function runLine(run) {
  if (run.state === 'queued') return 'Getting ready to test';
  if (run.state === 'running') return 'Testing now';
  if (run.state === 'error') return 'The run did not finish';
  if (run.state === 'cancelled') return 'The run was stopped';
  const c = run.counts;
  if (!c.total) return 'Nothing was tested';
  const parts = [`${c.passed} of ${plural(c.total, 'check')} passed`];
  if (c.failed) parts.push(`${c.failed} failed`);
  if (c.unverified) parts.push(`${c.unverified} not verified`);
  return parts.join(', ');
}

const stripMarkdown = (s) => String(s).replace(/[`*_]/g, '').replace(/\[([^\]]+)\]\([^)]+\)/g, '$1');
