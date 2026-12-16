// The TestNinja page in Jira (jira:globalPage, also opened from the command palette): what needs
// a reviewer, what is failing in the open sprint, what was merged without a run or approval, and
// the latest runs. One project or all.
import React, { useEffect, useState } from 'react';
import { GitMerge, GitPullRequest, History, XCircle } from 'lucide-react';
import { getDashboard } from '../api.js';
import { ago } from '@/lib/utils';
import { Field, Input, Segmented } from '@/components/ui/controls';
import Suites from '../suites/Suites.jsx';
import { Message, NinjaMark, Skeleton } from '@/components/kit';
import { TooltipProvider } from '@/components/ui/overlays';
import { Empty, IssueLink, ListCard, Row } from './common.jsx';

export default function Hub() {
  const [tab, setTab] = useState('overview');
  const [project, setProject] = useState('');
  const [applied, setApplied] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    setData(null);
    getDashboard('page', { project: applied || null, days: 14 }).then(setData).catch((e) => setError(e.message));
  }, [applied]);
  const site = data?.site;
  return (
    <TooltipProvider>
      <div className="@container min-h-screen bg-bg px-6 py-7 text-fg">
        <div className="mx-auto flex max-w-[1040px] flex-col gap-6">
          <header className="flex flex-wrap items-end gap-4">
            <NinjaMark size={40} />
            <div className="min-w-[220px] flex-1">
              <h1 className="m-0 text-[22px] font-bold leading-7 tracking-[-0.015em]">TestNinja</h1>
              <p className="m-0 text-[13px] text-muted">{tab === 'overview' ? 'What needs a reviewer, what is failing, and what slipped through' : 'Lasting tests for a feature, a flow or an API, proposed from your documents and the running app'}</p>
            </div>
            <Segmented label="View" value={tab} onChange={setTab} options={[{ value: 'overview', label: 'Overview' }, { value: 'suites', label: 'Test suites' }]} />
            {tab === 'overview' && <form className="w-48" onSubmit={(e) => { e.preventDefault(); setApplied(project.trim().toUpperCase()); }}>
              <Field label="Project" optional>
                <Input value={project} onChange={(e) => setProject(e.target.value)} onBlur={() => setApplied(project.trim().toUpperCase())} placeholder="All projects" />
              </Field>
            </form>}
          </header>
          {tab === 'suites' && <Suites site={site} />}
          {tab === 'overview' && error && <Message tone="danger" title="TestNinja could not load" onClose={() => setError(null)}>{error}</Message>}
          {tab !== 'overview' ? null : !data ? <div className="grid gap-4 @3xl:grid-cols-2"><Skeleton className="h-40" /><Skeleton className="h-40" /></div> : (
            <div className="grid gap-6 @3xl:grid-cols-2">
              <Section icon={<GitPullRequest />} title="Waiting for a reviewer" count={data.awaiting.length}>
                {data.awaiting.length === 0 && <Empty>Nothing is waiting for a review.</Empty>}
                {data.awaiting.map((i) => (
                  <Row key={`${i.key}-${i.pullRequest}`}>
                    <IssueLink site={site} issueKey={i.key} />
                    <span className="min-w-0 flex-1 truncate text-fg-2">{i.issueSummary}</span>
                    <span className="shrink-0 text-xs text-muted">#{i.pullRequest}, {ago(i.waitingSince)}</span>
                  </Row>
                ))}
              </Section>
              <Section icon={<XCircle />} title={data.failed[0]?.scope === 'sprint' || data.failed.length === 0 ? 'Failing in the open sprint' : 'Failing in the last 14 days'} count={data.failed.length}>
                {data.failed.length === 0 && <Empty>Nothing is failing.</Empty>}
                {data.failed.map((i) => (
                  <Row key={i.key}>
                    <IssueLink site={site} issueKey={i.key} />
                    <span className="min-w-0 flex-1 truncate text-fg-2">{i.failed[0]?.criterion || i.couldNotVerify[0]?.criterion || i.summary}</span>
                    <span className="shrink-0 text-xs font-semibold text-danger-text">{i.failed.length ? `${i.failed.length} failed` : `${i.couldNotVerify.length} unverified`}</span>
                  </Row>
                ))}
              </Section>
              <Section icon={<GitMerge />} title="Merged without a run or approval" count={data.merged.length}>
                {data.merged.length === 0 && <Empty>Every pull request merged in the last 14 days was tested and approved.</Empty>}
                {data.merged.map((i) => (
                  <Row key={`${i.key}-${i.pullRequest}`}>
                    <IssueLink site={site} issueKey={i.key} />
                    <span className="min-w-0 flex-1 truncate text-fg-2">#{i.pullRequest} {i.title}</span>
                    <span className="shrink-0 text-xs text-warning-text">{i.reason}</span>
                  </Row>
                ))}
              </Section>
              <Section icon={<History />} title="Latest runs" count={data.recent.length}>
                {data.recent.length === 0 && <Empty>No runs yet.</Empty>}
                {data.recent.map((i) => (
                  <Row key={i.runId || `${i.key}${i.createdAt}`}>
                    <IssueLink site={site} issueKey={i.key} />
                    <span className="min-w-0 flex-1 truncate text-fg-2">{i.issueSummary || i.title}</span>
                    <span className="shrink-0 text-xs text-muted">{i.statusLine}, {ago(i.createdAt)}</span>
                  </Row>
                ))}
              </Section>
            </div>
          )}
        </div>
      </div>
    </TooltipProvider>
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
