// "For you" on the TestNinja page (backend foryou.py): what waits for the person looking,
// oldest first, and their work in progress with its latest result.
//   Questions for you       TestNinja is stuck on a work item and asked you
//   Checks to do by hand    criteria handed to you
//   To review               pull requests waiting for a reviewer; yours (you reported or watch
//                           the work item) first
//   Your work items         assigned to you and not done, with TestNinja's latest result
//   Customers to reply to   service requests whose fix is tested and merged
import React, { useEffect, useState } from 'react';
import { CircleHelp, GitPullRequest, Hand, Megaphone, SquareCheckBig } from 'lucide-react';
import { getForYou } from '../api.js';
import { ago, plural } from '@/lib/utils';
import { Badge } from '@/components/ui/controls';
import { Message, Skeleton } from '@/components/kit';
import { Empty, IssueLink, ItemStatus, ListCard, Row } from './common.jsx';

const ASKED = { criteria: 'Confirm acceptance criteria', preview: 'Say where the pull request runs', sign_in: 'Add a sign-in' };

export default function ForYou({ project, site: givenSite }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    setData(null);
    getForYou(project).then(setData).catch((e) => setError(e.message));
  }, [project]);
  if (error) return <Message tone="danger" title="TestNinja could not load" onClose={() => setError(null)}>{error}</Message>;
  if (!data) return <div className="grid gap-4 @3xl:grid-cols-2"><Skeleton className="h-40" /><Skeleton className="h-40" /><Skeleton className="h-40" /></div>;
  const site = data.site || givenSite;
  const mine = data.reviews.filter((r) => r.yours);
  const waiting = data.questions.length + data.checks.length + mine.length + data.replies.length;
  const today = new Date(data.today).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 className="m-0 text-[17px] font-bold leading-6">{waiting ? `${plural(waiting, 'thing')} ${waiting === 1 ? 'waits' : 'wait'} for you` : 'Nothing waits for you'}</h2>
        <p className="m-0 text-[13px] text-muted">{today}</p>
      </div>
      <div className="grid gap-6 @3xl:grid-cols-2">
        {data.questions.length > 0 && (
          <Section icon={<CircleHelp />} title="Questions for you" count={data.questions.length}>
            {data.questions.map((q) => (
              <Row key={q.id}>
                <IssueLink site={site} issueKey={q.issueKey} />
                <span className="min-w-0 flex-1 truncate text-fg-2">{ASKED[q.kind]}{q.summary ? `: ${q.summary}` : ''}</span>
                <span className="shrink-0 text-xs text-muted">{ago(q.createdAt)}</span>
              </Row>
            ))}
          </Section>
        )}
        {data.checks.length > 0 && (
          <Section icon={<Hand />} title="Checks to do by hand" count={data.checks.length}>
            {data.checks.map((c) => (
              <Row key={`${c.runId}-${c.position}`}>
                <IssueLink site={site} issueKey={c.issueKey} />
                <span className="min-w-0 flex-1 truncate text-fg-2">{c.criterion}</span>
                <span className="shrink-0 text-xs text-muted">{ago(c.since)}</span>
              </Row>
            ))}
          </Section>
        )}
        <Section icon={<GitPullRequest />} title="To review" count={data.reviews.length}>
          {data.reviews.length === 0 && <Empty>No pull request is waiting for a reviewer.</Empty>}
          {data.reviews.map((r) => (
            <Row key={`${r.key}-${r.pullRequest}`}>
              <IssueLink site={site} issueKey={r.key} />
              <span className="min-w-0 flex-1 truncate text-fg-2">{r.summary}</span>
              {r.yours && <Badge tone="warning" size="sm">Yours</Badge>}
              <span className="shrink-0 text-xs text-muted">#{r.pullRequest}, {ago(r.waitingSince)}</span>
            </Row>
          ))}
        </Section>
        <Section icon={<SquareCheckBig />} title="Your work items" count={data.workItems.length}>
          {data.workItems.length === 0 && <Empty>Nothing assigned to you is in progress.</Empty>}
          {data.workItems.map((w) => (
            <Row key={w.key}>
              <IssueLink site={site} issueKey={w.key} />
              <span className="min-w-0 flex-1 truncate text-fg-2">{w.summary}</span>
              <ItemStatus status={w.status} />
              {w.approval && w.approval !== 'No pull request' && <ItemStatus status={w.approval} />}
            </Row>
          ))}
        </Section>
        {data.replies.length > 0 && (
          <Section icon={<Megaphone />} title="Customers to reply to" count={data.replies.length}>
            {data.replies.map((r) => (
              <Row key={r.requestKey}>
                <IssueLink site={site} issueKey={r.requestKey} />
                <span className="min-w-0 flex-1 truncate text-fg-2">Fixed in {r.bug}; the reply is drafted</span>
                <span className="shrink-0 text-xs text-muted">{ago(r.since)}</span>
              </Row>
            ))}
          </Section>
        )}
      </div>
    </div>
  );
}

function Section({ icon, title, count, children }) {
  return (
    <section className="flex flex-col gap-2.5">
      <h2 className="m-0 flex items-center gap-2 text-[15px] font-semibold [&_svg]:size-4 [&_svg]:text-muted">
        {icon}{title}<span className="text-[13px] font-normal text-muted">{count}</span>
      </h2>
      <ListCard>{children}</ListCard>
    </section>
  );
}
