// The TestNinja tab in a work item's Activity section (jira:issueActivity), next to Comments
// and History: everything that happened around the work item's testing, newest first. A new
// commit starts a new group, so it reads as rounds: the run on a commit, who approved or asked
// for changes and why, notes on single criteria, bugs filed and fixed, share links and how often
// they were opened, and the pull requests themselves. Read from backend activity.py.
import React, { useEffect, useMemo, useState } from 'react';
import { events } from '@forge/bridge';
import {
  Bug, CheckCheck, Eye, GitCommitHorizontal, GitMerge, GitPullRequest, GitPullRequestClosed, Link2, MessageSquare, Undo2, X,
} from 'lucide-react';
import { getActivity } from '../api.js';
import { ScreenLogo, HostLogo } from '@/components/brands';
import { Flag } from '@/components/places';
import { ago, cn, openLink, plural } from '@/lib/utils';
import { useUserNames } from '@/lib/users';
import { Segmented } from '@/components/ui/controls';
import { Tooltip, TooltipProvider } from '@/components/ui/overlays';
import { Avatar, Message, Skeleton, StatusMark } from '@/components/kit';

const FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'runs', label: 'Runs' },
  { value: 'reviews', label: 'Reviews' },
  { value: 'notes', label: 'Notes and bugs' },
];
const IN = {
  all: () => true,
  runs: (e) => e.kind === 'run',
  reviews: (e) => e.kind === 'approval' || e.kind === 'pr',
  notes: (e) => ['note', 'bug', 'fixed', 'share'].includes(e.kind),
};
const OUTCOME_TONE = { passed: 'success', failed: 'danger', unverified: 'warning', error: 'danger', running: 'information', neutral: 'neutral' };
const SCREEN_NAME = { desktop: 'Desktop', tablet: 'Tablet', phone: 'Phone', firefox: 'Firefox', edge: 'Edge', safari: 'Safari', android: 'Android', ios: 'iPhone' };

export default function Activity({ context }) {
  const issueKey = context?.extension?.issue?.key;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState('all');
  useEffect(() => {
    if (!issueKey) return undefined;
    let live = true;
    const load = () => getActivity(issueKey).then((d) => { if (live) { setData(d); setError(null); } }).catch((e) => live && setError(e.message));
    load();
    // Jira tells open work item modules when the work item changes (a comment, a field):
    // TestNinja's own writes count, so the feed catches up after a run or an approval.
    let sub = null;
    try { Promise.resolve(events.on('JIRA_ISSUE_CHANGED', load)).then((s) => { sub = s; }).catch(() => {}); } catch { /* outside Jira */ }
    const timer = setInterval(load, 30000);
    return () => { live = false; clearInterval(timer); try { sub?.unsubscribe?.(); } catch { /* ignore */ } };
  }, [issueKey]);
  const ids = useMemo(() => (data?.events || []).map((e) => e.accountId).filter(Boolean), [data]);
  const names = useUserNames(ids);
  const shown = useMemo(() => (data?.events || []).filter(IN[filter]), [data, filter]);

  if (error) return <div className="p-1"><Message tone="danger" title="TestNinja could not load its history">{error}</Message></div>;
  if (!data) return <div className="flex flex-col gap-3 p-1"><Skeleton className="h-6 w-64" /><Skeleton className="h-14" /><Skeleton className="h-14" /></div>;
  const c = data.counts || {};
  if (!data.events.length) {
    return <p className="m-0 py-3 text-[13px] text-muted">TestNinja has not tested this work item yet. Runs, approvals, notes on criteria and bugs filed from failures will show here.</p>;
  }
  // A commit header before the first event of each new commit (events without one, such as a
  // share link, stay where they happened).
  let lastCommit = null;
  const rows = [];
  for (const e of shown) {
    if (e.commit && e.commit !== lastCommit) {
      rows.push({ header: e.commit, pr: e.pullRequest });
      lastCommit = e.commit;
    }
    rows.push({ event: e });
  }
  return (
    <TooltipProvider>
      <div className="flex flex-col gap-3 text-fg">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Segmented size="sm" label="Show" value={filter} onChange={setFilter} options={FILTERS} />
          <span className="text-xs text-muted">
            {plural(c.runs || 0, 'run')}, {plural(c.approvals || 0, 'approval')}
            {c.changes ? `, ${plural(c.changes, 'change request')}` : ''}{c.bugs ? `, ${plural(c.bugs, 'bug')}` : ''}
          </span>
        </div>
        {shown.length === 0 && <p className="m-0 py-2 text-[13px] text-muted">Nothing of this kind yet.</p>}
        <ol className="m-0 flex list-none flex-col p-0">
          {rows.map((r, i) => (r.header
            ? <CommitHeader key={`h-${r.header}-${i}`} sha={r.header} first={i === 0} />
            : <EventRow key={`${r.event.kind}-${r.event.at}-${i}`} e={r.event} names={names} />))}
        </ol>
      </div>
    </TooltipProvider>
  );
}

function CommitHeader({ sha, first }) {
  return (
    <li className={cn('flex items-center gap-2 pb-1.5 text-xs font-semibold text-muted', !first && 'mt-3 border-t border-line pt-3')}>
      <GitCommitHorizontal className="size-4" aria-hidden="true" />
      Commit <span className="font-mono font-medium text-fg-2">{sha.slice(0, 7)}</span>
    </li>
  );
}

// One line of the feed: who (an avatar) or what (a mark), the sentence, details under it, and
// when on the right.
function EventRow({ e, names }) {
  const person = e.accountId ? (names[e.accountId] || 'A teammate') : null;
  return (
    <li className="flex min-w-0 gap-3 py-2">
      <Lead e={e} person={person} />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex min-w-0 items-baseline gap-2">
          <p className="m-0 min-w-0 flex-1 text-[13px] leading-5 text-fg">
            {person && <strong className="font-semibold">{person} </strong>}
            <Sentence e={e} />
          </p>
          <Tooltip content={e.at ? new Date(e.at).toLocaleString() : ''}>
            <time dateTime={e.at} className="shrink-0 text-xs text-muted">{ago(e.at)}</time>
          </Tooltip>
        </div>
        <Details e={e} />
      </div>
    </li>
  );
}

function Lead({ e, person }) {
  if (e.kind === 'run') return <span className="flex size-7 shrink-0 items-center justify-center"><StatusMark tone={OUTCOME_TONE[e.outcome]} size={20} label={e.outcome} /></span>;
  if (person) return <Avatar label={person} size={28} />;
  const Icon = e.kind === 'fixed' ? CheckCheck : e.kind === 'pr' ? (e.merged ? GitMerge : e.text === 'declined' ? GitPullRequestClosed : GitPullRequest) : Link2;
  return (
    <span className="flex size-7 shrink-0 items-center justify-center rounded-full border border-line text-muted">
      <Icon className="size-3.5" aria-hidden="true" />
    </span>
  );
}

function Sentence({ e }) {
  switch (e.kind) {
    case 'run':
      // "Pull request #4 started a run", not "The pull request started a run on pull request #4".
      if (e.pullRequest && e.text.startsWith('The pull request')) return <>Pull request #{e.pullRequest}{e.text.slice('The pull request'.length)}</>;
      return <>{e.text}{e.pullRequest ? ` on pull request #${e.pullRequest}` : ''}{e.suite ? ' (test suite)' : ''}</>;
    case 'approval':
      return <>{e.text}</>;
    case 'note':
      return <>{e.text} <q className="text-fg-2">{e.criterion || 'a criterion'}</q></>;
    case 'bug':
      return <>{e.text}: <span className="font-semibold">{e.bug}</span></>;
    case 'fixed':
      return <>{e.text}: <span className="font-semibold">{e.bug}</span></>;
    case 'share':
      return <>{e.text}</>;
    case 'pr': {
      const label = `pull request #${e.pullRequest}`;
      const link = e.url ? <a href={e.url} onClick={(ev) => openLink(ev, e.url)} className="font-semibold">{label}</a> : label;
      if (e.text === 'opened') return <>{!e.accountId && (e.author ? <strong className="font-semibold">{e.author} </strong> : 'Someone ')}opened {link} <span className="text-fg-2">{e.title}</span></>;
      return <>{link} was {e.text}</>;
    }
    default:
      return <>{e.text}</>;
  }
}

function Details({ e }) {
  if (e.kind === 'run') {
    const outcome = e.state === 'error' ? (e.error || 'The run could not finish.')
      : e.state === 'cancelled' ? 'Stopped before it finished.'
        : e.outcome === 'running' ? 'Testing now.' : e.summary;
    return (
      <div className="flex flex-col gap-1.5">
        {outcome && <p className={cn('m-0 text-[13px] leading-5', e.outcome === 'failed' || e.outcome === 'error' ? 'text-danger-text' : 'text-fg-2')}>{outcome}{e.outdated ? ' Outdated: a newer commit was pushed.' : ''}</p>}
        {e.failedCriteria?.length > 0 && (
          <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-[13px] text-fg-2">
            {e.failedCriteria.map((t) => <li key={t} className="flex gap-1.5"><X className="mt-[3px] size-3.5 shrink-0 text-danger-text" strokeWidth={2.5} aria-hidden="true" /><span className="min-w-0">{t}</span></li>)}
          </ul>
        )}
        <div className="flex flex-wrap items-center gap-1.5">
          {e.screens.map((s) => (
            <span key={s} className="inline-flex h-5 items-center gap-1 rounded-full border border-line px-2 text-[11px] font-semibold text-fg-2">
              <ScreenLogo screen={s} className="size-3" />{SCREEN_NAME[s] || s}
            </span>
          ))}
          {e.places.map((p) => (
            <span key={p} className="inline-flex h-5 items-center gap-1 rounded-full border border-line px-2 text-[11px] font-semibold uppercase text-fg-2"><Flag country={p.length === 2 ? p : null} className="text-[12px]" />{p.length === 2 ? p : 'Own proxy'}</span>
          ))}
          {e.preset && <span className="text-[11px] text-muted">Preset {e.preset}</span>}
          {e.account && <span className="text-[11px] text-muted">Signed in as {e.account}</span>}
        </div>
        {e.steering && <p className="m-0 text-xs text-muted">Instructions: {e.steering}</p>}
      </div>
    );
  }
  if (e.kind === 'approval' && e.reason) {
    return <Quote tone={e.decision === 'approved' ? 'neutral' : 'danger'}>{e.reason}</Quote>;
  }
  if (e.kind === 'note' && e.body) {
    return <Quote icon={e.note === 'wrong' ? <Undo2 /> : e.note === 'known_issue' ? <Bug /> : <MessageSquare />}>{e.body}</Quote>;
  }
  if (e.kind === 'bug' && e.criterion) return <p className="m-0 text-xs text-muted">From: {e.criterion}</p>;
  if (e.kind === 'share') {
    const state = e.revokedAt ? 'Revoked' : new Date(e.expiresAt) < new Date() ? 'Expired' : `Expires ${new Date(e.expiresAt).toLocaleDateString()}`;
    return (
      <p className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
        <span className="inline-flex items-center gap-1"><Eye className="size-3.5" aria-hidden="true" />{e.views ? `Opened ${plural(Number(e.views), 'time')}, last ${ago(e.lastView)}` : 'Not opened yet'}</span>
        <span>{state}</span>
      </p>
    );
  }
  if (e.kind === 'pr' && e.repo) {
    return <p className="m-0 flex items-center gap-1.5 text-xs text-muted"><HostLogo host={e.host} className="size-3.5" />{e.repo}</p>;
  }
  return null;
}

function Quote({ children, tone, icon }) {
  return (
    <blockquote className={cn('m-0 flex gap-2 border-l-2 pl-2.5 text-[13px] leading-5 text-fg-2 [&_svg]:mt-[3px] [&_svg]:size-3.5 [&_svg]:shrink-0 [&_svg]:text-muted', tone === 'danger' ? 'border-danger' : 'border-line-strong')}>
      {icon}<span className="min-w-0 whitespace-pre-wrap">{children}</span>
    </blockquote>
  );
}
