// "For you" on the TestNinja page (backend foryou.py): what waits for the person looking and
// their work in progress, beside the latest runs on the site.
//   A greeting with the day and how much waits, then four figures.
//   Waiting for you   one list, oldest first, each with the step to take:
//                     questions TestNinja asked (it is stuck on a work item), checks to do by
//                     hand, pull requests to review (yours first: you reported or watch the work
//                     item), customers to reply to (their fix is tested and merged)
//   Your work items   assigned to you and not done, with TestNinja's latest result
//   Latest runs       the newest runs on the site (from the page's dashboard data)
import React, { useEffect, useState } from 'react';
import { ArrowRight, CircleHelp, GitPullRequest, Hand, History, Inbox, Megaphone, SquareCheckBig } from 'lucide-react';
import { getForYou } from '../api.js';
import { useUserNames } from '@/lib/users';
import { ago, openLink, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/controls';
import { Message, Skeleton, StatusMark } from '@/components/kit';
import { IssueLink, ItemStatus, Panel, PanelEmpty, StatCard, runResult } from './common.jsx';

const ASKED = { criteria: 'Confirm the acceptance criteria', preview: 'Say where the pull request runs', sign_in: 'Add a sign-in' };

export default function ForYou({ project, site: givenSite, recent, onOpenOverview }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    setData(null);
    getForYou(project).then(setData).catch((e) => setError(e.message));
  }, [project]);
  const names = useUserNames(data?.me ? [data.me] : []);
  if (error) return <Message tone="danger" title="TestNinja could not load" onClose={() => setError(null)}>{error}</Message>;
  if (!data) {
    return (
      <div className="flex flex-col gap-5">
        <Skeleton className="h-16 w-80" />
        <div className="grid gap-4 @2xl:grid-cols-2 @5xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[112px] rounded-2xl" />)}</div>
        <div className="grid gap-5 @5xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]"><Skeleton className="h-72 rounded-2xl" /><Skeleton className="h-72 rounded-2xl" /></div>
      </div>
    );
  }
  const site = data.site || givenSite;
  const browse = (key) => (site ? `${site.replace(/\/$/, '')}/browse/${key}` : null);

  // Everything that waits, in one list: what to do, on which work item, since when.
  const waiting = [
    ...data.questions.map((q) => ({ id: `q${q.id}`, icon: <CircleHelp />, what: ASKED[q.kind] || 'Answer a question', key: q.issueKey, text: q.summary, at: q.createdAt, step: 'Answer' })),
    ...data.checks.map((c) => ({ id: `c${c.runId}-${c.position}`, icon: <Hand />, what: 'Check by hand', key: c.issueKey, text: c.criterion, at: c.since, step: 'Check' })),
    ...data.reviews.map((r) => ({ id: `r${r.key}-${r.pullRequest}`, icon: <GitPullRequest />, what: `Review pull request #${r.pullRequest}`, key: r.key, text: r.summary, at: r.waitingSince, step: 'Review', yours: r.yours })),
    ...data.replies.map((r) => ({ id: `s${r.requestKey}`, icon: <Megaphone />, what: 'Reply to the customer', key: r.requestKey, text: `Fixed in ${r.bug}. The reply is drafted.`, at: r.since, step: 'Reply' })),
  ].sort((a, b) => (a.at || '').localeCompare(b.at || ''));
  const yours = data.reviews.filter((r) => r.yours).length;
  const failing = data.workItems.filter((w) => w.status === 'Failed').length;

  const now = new Date(data.today);
  const hour = new Date().getHours();
  const hello = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const first = (names[data.me] || '').split(' ')[0];
  const runs = (recent || []).slice(0, 8);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <p className="m-0 text-[13px] font-medium text-muted">{now.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}</p>
        <h2 className="m-0 mt-0.5 text-[26px] font-bold leading-8 tracking-[-0.02em]">{first ? `${hello}, ${first}` : hello}</h2>
        <p className="m-0 mt-1 text-[14px] text-fg-2">
          {waiting.length
            ? `${plural(waiting.length, 'thing')} ${waiting.length === 1 ? 'waits' : 'wait'} for you. The oldest is from ${ago(waiting[0].at)}.`
            : 'You are all caught up. Nothing waits for you right now.'}
        </p>
      </div>

      <div className="grid gap-4 @2xl:grid-cols-2 @5xl:grid-cols-4">
        <StatCard icon={<CircleHelp />} label="Questions for you" value={data.questions.length}
          note={data.questions.length ? 'TestNinja needs an answer to go on' : 'No open questions'} />
        <StatCard icon={<Hand />} label="Checks by hand" value={data.checks.length}
          note={data.checks.length ? 'Criteria only a person can check' : 'Nothing to check by hand'} />
        <StatCard icon={<GitPullRequest />} label="To review" value={data.reviews.length}
          note={data.reviews.length ? (yours ? `${yours} on your work items` : 'Tested and waiting for a reviewer') : 'No pull request waits'} />
        <StatCard icon={<SquareCheckBig />} label="Your work items" value={data.workItems.length} tone={failing ? 'danger' : null}
          note={data.workItems.length ? (failing ? `${failing} failing their checks` : 'In progress') : 'Nothing in progress'} />
      </div>

      <div className="grid items-start gap-5 @5xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-5">
          <Panel icon={<Inbox />} title="Waiting for you" count={waiting.length}>
            {waiting.length === 0 ? (
              <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
                <StatusMark tone="success" size={36} />
                <p className="m-0 mt-1 text-[15px] font-semibold">All caught up</p>
                <p className="m-0 max-w-[420px] text-[13px] leading-5 text-muted">
                  Questions TestNinja asks you, checks to do by hand and pull requests to review show up here, oldest first.
                </p>
              </div>
            ) : (
              <ul className="m-0 list-none divide-y divide-line p-0">
                {waiting.map((w) => (
                  <li key={w.id} className="flex items-center gap-3.5 px-5 py-3.5">
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-[10px] border border-line text-accent-text [&_svg]:size-[17px]">{w.icon}</span>
                    <div className="min-w-0 flex-1">
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="truncate text-[13px] font-semibold">{w.what}</span>
                        {w.yours && <Badge tone="outline" size="sm">Yours</Badge>}
                      </div>
                      <div className="flex min-w-0 items-center gap-2 text-[13px] text-muted">
                        <IssueLink site={site} issueKey={w.key} className="font-medium" />
                        <span className="truncate">{w.text}</span>
                      </div>
                    </div>
                    <span className="hidden shrink-0 text-xs text-muted @3xl:inline">{ago(w.at)}</span>
                    <Button size="sm" onClick={(e) => openLink(e, browse(w.key))}>{w.step}</Button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel icon={<SquareCheckBig />} title="Your work items" count={data.workItems.length}>
            {data.workItems.length === 0 ? <PanelEmpty title="Nothing in progress">Work items assigned to you show up here with TestNinja’s latest result.</PanelEmpty> : (
              <ul className="m-0 list-none divide-y divide-line p-0">
                {data.workItems.map((w) => (
                  <li key={w.key} className="flex items-center gap-3 px-5 py-3 text-[13px]">
                    <IssueLink site={site} issueKey={w.key} />
                    <span className="min-w-0 flex-1 truncate text-fg-2">{w.summary}</span>
                    <ItemStatus status={w.status} />
                    {w.approval && w.approval !== 'No pull request' && <ItemStatus status={w.approval} />}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>

        <Panel icon={<History />} title="Latest runs on this site"
          action={onOpenOverview && <Button variant="subtle" size="sm" onClick={onOpenOverview}>Overview<ArrowRight aria-hidden="true" /></Button>}>
          {runs.length === 0 ? <PanelEmpty title="No runs yet">They show up here as people test work items and pull requests.</PanelEmpty> : (
            <ul className="m-0 list-none divide-y divide-line p-0">
              {runs.map((r) => {
                const res = runResult(r.statusLine, r.state);
                return (
                  <li key={r.runId || `${r.key}${r.createdAt}`} className="flex items-start gap-3 px-5 py-3 text-[13px]">
                    <StatusMark tone={res.tone} size={16} className="mt-0.5 shrink-0" label={r.statusLine} />
                    <div className="min-w-0 flex-1">
                      <div className="flex min-w-0 items-center gap-2">
                        <IssueLink site={site} issueKey={r.key} />
                        <span className="truncate text-fg-2">{r.issueSummary || r.title}</span>
                      </div>
                      <span className="text-xs text-muted">{r.statusLine}, {ago(r.createdAt)}</span>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
