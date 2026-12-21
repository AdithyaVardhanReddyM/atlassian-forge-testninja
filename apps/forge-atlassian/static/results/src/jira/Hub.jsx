// The TestNinja page in Jira (jira:globalPage, also opened from the command palette).
//   For you      what waits for the person looking: questions TestNinja asked them, checks to
//                do by hand, pull requests to review, their work items (ForYou.jsx)
//   Overview     what needs a reviewer, what is failing in the open sprint, what was merged
//                without a run or approval, and the latest runs
//   Report       the quality report: every run of a period in charts (Report.jsx), which can be
//                published to Confluence as a page with the same charts
//   App map      every screen of the app with its picture and the moves between screens, what
//                the tests cover, what explorer agents found, designs and platforms (AppMap.jsx)
//   Test suites  lasting tests proposed from documents and the app
//   Approvals    who let which change through, on what evidence; CSV for audits (Audit.jsx)
// On a new site a welcome card offers the ways in (Welcome.jsx).
// One project or all; on a project's own TestNinja tab, that project. The view is in the address (…/map, or …/coverage from older links), so a
// link can open it.
import React, { useEffect, useRef, useState } from 'react';
import { view } from '@forge/bridge';
import { BookOpen, ExternalLink, FolderKanban, GitMerge, GitPullRequest, History, XCircle } from 'lucide-react';
import { getDashboard, getQuality, getWelcome, publishQuality } from '../api.js';
import { ago, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Input, Segmented } from '@/components/ui/controls';
import Suites from '../suites/Suites.jsx';
import AppMap from './AppMap.jsx';
import Report from './Report.jsx';
import ForYou from './ForYou.jsx';
import Audit from './Audit.jsx';
import Welcome from './Welcome.jsx';
import Bulk, { requestFromPath } from './Bulk.jsx';
import { Message, NinjaMark, Skeleton } from '@/components/kit';
import { TooltipProvider } from '@/components/ui/overlays';
import { Empty, IssueLink, ListCard, Row } from './common.jsx';

const TABS = ['foryou', 'overview', 'report', 'map', 'suites', 'approvals'];
// Older links (pull request comments, Confluence pages) open the map as /coverage.
const ALIAS = { coverage: 'map' };
const viewOf = (path) => { const first = (path || '').split('/').filter(Boolean)[0]; return ALIAS[first] || first; };

export default function Hub({ fixedProject = null }) {
  const [tab, setTabState] = useState('foryou');
  const [welcome, setWelcome] = useState(null);
  useEffect(() => { getWelcome().then(setWelcome).catch(() => setWelcome(null)); }, []);
  const [suiteOpen, setSuiteOpen] = useState(null);
  // Opened from a sprint's or a backlog's menu: test those work items (/bulk/sprint/<id>).
  const [bulk, setBulk] = useState(null);
  const history = useRef(null);
  useEffect(() => {
    // The page's own address: /coverage, /suites… opens that view (links from work items, pull
    // request comments and Confluence pages land on the coverage map this way).
    let off = null;
    try {
      view.createHistory?.().then((h) => {
        history.current = h;
        const first = viewOf(h.location?.pathname);
        if (TABS.includes(first)) setTabState(first);
        if (first === 'bulk' && requestFromPath(h.location?.pathname)) { setBulk(requestFromPath(h.location?.pathname)); setTabState('bulk'); }
        off = h.listen?.((loc) => {
          const next = viewOf(loc?.pathname || loc?.location?.pathname);
          if (TABS.includes(next)) setTabState(next);
        });
      }).catch(() => {});
    } catch { /* outside Jira */ }
    return () => { try { off?.(); } catch { /* ignore */ } };
  }, []);
  const setTab = (next) => {
    setTabState(next);
    setBulk(null);
    if (next !== 'suites') setSuiteOpen(null);
    try { history.current?.push(`/${next}`); } catch { /* ignore */ }
  };
  const openSuite = (id) => { setSuiteOpen(id || null); setTab('suites'); };
  // On a project's own TestNinja tab (jira:projectPage) the project is fixed.
  const [project, setProject] = useState(fixedProject || '');
  const [applied, setApplied] = useState(fixedProject || '');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [days, setDays] = useState('30');
  const [quality, setQuality] = useState(null);
  const [published, setPublished] = useState(null);
  const [publishing, setPublishing] = useState(false);
  useEffect(() => {
    setData(null);
    getDashboard('page', { project: applied || null, days: 14 }).then(setData).catch((e) => setError(e.message));
  }, [applied]);
  useEffect(() => {
    if (tab !== 'report') return;
    setQuality(null);
    setPublished(null);
    getQuality(applied || null, Number(days)).then(setQuality).catch((e) => setError(e.message));
  }, [tab, applied, days]);
  const publish = async () => {
    setPublishing(true);
    try { setPublished(await publishQuality(applied || null, Number(days))); setError(null); } catch (e) { setError(e.message); } finally { setPublishing(false); }
  };
  const site = data?.site;
  const projectFilter = fixedProject ? null : (
    <form role="search" className="relative w-44" onSubmit={(e) => { e.preventDefault(); setApplied(project.trim().toUpperCase()); }}>
      <FolderKanban className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
      <Input value={project} onChange={(e) => setProject(e.target.value)} onBlur={() => setApplied(project.trim().toUpperCase())}
        placeholder="All projects" aria-label="Project key, or empty for every project" title="A project key, such as KAN. Empty shows every project." className="pl-8" />
    </form>
  );
  const SUBTITLE = {
    foryou: 'What waits for you, and your work in progress',
    bulk: 'Test many work items at once, each on its pull request’s preview',
    approvals: 'Who let which change through, on what evidence',
    overview: 'What needs a reviewer, what is failing, and what slipped through',
    report: 'Every run rolled up: pass rate, why checks fail, accessibility and visual changes',
    suites: 'Lasting tests for a feature, a flow or an API, proposed from your documents and the running app',
    map: 'Every screen of your app: what tests cover, what explorers found, designs and platforms',
  };
  return (
    <TooltipProvider>
      <div className="@container min-h-screen bg-bg px-6 py-7 text-fg">
        {/* One width for every view (the coverage map needs the room), so switching views never
            moves the title or the switcher. */}
        <div className="mx-auto flex max-w-[1320px] flex-col gap-6">
          {/* The header holds only the title and the view switcher, so the switcher stays in one
              place on every view; filters live in the toolbar under it. */}
          <header className="flex flex-wrap items-center gap-4">
            <NinjaMark size={40} />
            <div className="min-w-[220px] flex-1">
              <h1 className="m-0 text-[22px] font-bold leading-7 tracking-[-0.015em]">{fixedProject ? `TestNinja in ${fixedProject}` : 'TestNinja'}</h1>
              <p className="m-0 text-[13px] text-muted">{SUBTITLE[tab]}</p>
            </div>
            <Segmented label="View" value={tab} onChange={setTab} options={[{ value: 'foryou', label: 'For you' }, { value: 'overview', label: 'Overview' }, { value: 'report', label: 'Report' }, { value: 'map', label: 'App map' }, { value: 'suites', label: 'Test suites' }, { value: 'approvals', label: 'Approvals' }]} />
          </header>
          {bulk && <Bulk request={bulk} onDone={() => setTab('foryou')} />}
          {!bulk && welcome?.show && <Welcome state={welcome} onClose={() => setWelcome({ ...welcome, show: false })} />}
          {tab === 'foryou' && <ForYou project={applied || null} site={site} />}
          {tab === 'approvals' && <Audit project={applied || null} filter={projectFilter} />}
          {tab !== 'suites' && tab !== 'map' && tab !== 'foryou' && tab !== 'approvals' && tab !== 'bulk' && (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3">
                {projectFilter}
                {tab === 'report' && (
                  <Segmented label="Period" value={days} onChange={setDays}
                    options={[{ value: '7', label: '7 days' }, { value: '14', label: '14 days' }, { value: '30', label: '30 days' }, { value: '90', label: '90 days' }]} />
                )}
              </div>
              {tab === 'report' && (
                <span className="flex items-center gap-2">
                  {published && (
                    <Button variant="link" size="sm" onClick={(e) => openLink(e, published.url)}>Open the page<ExternalLink aria-hidden="true" /></Button>
                  )}
                  <Button loading={publishing} disabled={!quality?.hasData} onClick={publish} title="Write this report to a Confluence page, with the same charts">
                    {!publishing && <BookOpen aria-hidden="true" />}{published ? 'Published, update again' : 'Publish to Confluence'}
                  </Button>
                </span>
              )}
            </div>
          )}
          {tab === 'suites' && <Suites key={suiteOpen || 'list'} site={site} openId={suiteOpen} />}
          {/* The coverage map puts the project filter in its own toolbar, beside the app and the
              period, so the view has one row of controls like the others. */}
          {tab === 'map' && <AppMap project={applied || null} site={site} onOpenSuite={openSuite} filter={projectFilter} />}
          {tab === 'report' && error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
          {tab === 'report' && (quality ? <Report data={quality} /> : (
            <div className="grid gap-4 @3xl:grid-cols-3"><Skeleton className="h-28" /><Skeleton className="h-28" /><Skeleton className="h-28" /><Skeleton className="h-56 @3xl:col-span-2" /><Skeleton className="h-56" /></div>
          ))}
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
                    <span className="shrink-0 text-xs font-semibold text-danger-text">{i.failed.length ? `${i.failed.length} failed` : `${i.couldNotVerify.length} not verified`}</span>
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
