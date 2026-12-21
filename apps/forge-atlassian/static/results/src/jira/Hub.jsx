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
import { BookOpen, ChartColumn, ExternalLink, FolderKanban, Inbox, LayoutDashboard, ListChecks, Map as MapIcon, ShieldCheck } from 'lucide-react';
import { getDashboard, getQuality, getWelcome, publishQuality } from '../api.js';
import { openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Input, Segmented } from '@/components/ui/controls';
import Suites from '../suites/Suites.jsx';
import AppMap from './AppMap.jsx';
import Report from './Report.jsx';
import ForYou from './ForYou.jsx';
import Audit from './Audit.jsx';
import Overview from './Overview.jsx';
import Welcome from './Welcome.jsx';
import Bulk, { requestFromPath } from './Bulk.jsx';
import { Message, NinjaMark, Skeleton } from '@/components/kit';
import { TooltipProvider } from '@/components/ui/overlays';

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
  const VIEWS = [
    { value: 'foryou', label: 'For you', Icon: Inbox },
    { value: 'overview', label: 'Overview', Icon: LayoutDashboard },
    { value: 'report', label: 'Report', Icon: ChartColumn },
    { value: 'map', label: 'App map', Icon: MapIcon },
    { value: 'suites', label: 'Test suites', Icon: ListChecks },
    { value: 'approvals', label: 'Approvals', Icon: ShieldCheck },
  ];
  return (
    <TooltipProvider>
      {/* Full width: the page uses all of Jira's frame, the header and tabs on top. */}
      <div className="@container min-h-screen bg-bg text-fg">
        <header className="border-b border-line px-6 pt-6 @3xl:px-8">
          <div className="flex flex-wrap items-center gap-3.5">
            <NinjaMark size={40} />
            <div className="min-w-[220px] flex-1">
              <h1 className="m-0 text-[22px] font-bold leading-7 tracking-[-0.015em]">{fixedProject ? `TestNinja in ${fixedProject}` : 'TestNinja'}</h1>
              <p className="m-0 text-[13px] text-muted">{SUBTITLE[tab]}</p>
            </div>
          </div>
          <nav role="tablist" aria-label="View" className="-mb-px mt-4 flex gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {VIEWS.map((v) => {
              const on = tab === v.value;
              return (
                <button key={v.value} type="button" role="tab" aria-selected={on} onClick={() => setTab(v.value)}
                  className={'inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-t-md border-0 border-b-2 border-solid bg-transparent px-2.5 py-2.5 text-[13px] transition-colors duration-150 focus-visible:outline-offset-[-2px] [&_svg]:size-4 '
                    + (on ? 'border-accent font-semibold text-fg [&_svg]:text-accent' : 'border-transparent font-medium text-muted hover:text-fg')}>
                  <v.Icon aria-hidden="true" />{v.label}
                </button>
              );
            })}
          </nav>
        </header>
        <main className="flex flex-col gap-6 px-6 py-6 @3xl:px-8 @3xl:py-7">
          {bulk && <Bulk request={bulk} onDone={() => setTab('foryou')} />}
          {!bulk && welcome?.show && <Welcome state={welcome} onClose={() => setWelcome({ ...welcome, show: false })} />}
          {tab === 'foryou' && <ForYou project={applied || null} site={site} recent={data?.recent} onOpenOverview={() => setTab('overview')} />}
          {tab === 'approvals' && <Audit project={applied || null} filter={projectFilter} />}
          {tab === 'report' && (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3">
                {projectFilter}
                <Segmented label="Period" value={days} onChange={setDays}
                  options={[{ value: '7', label: '7 days' }, { value: '14', label: '14 days' }, { value: '30', label: '30 days' }, { value: '90', label: '90 days' }]} />
              </div>
              <span className="flex items-center gap-2">
                {published && (
                  <Button variant="link" size="sm" onClick={(e) => openLink(e, published.url)}>Open the page<ExternalLink aria-hidden="true" /></Button>
                )}
                <Button loading={publishing} disabled={!quality?.hasData} onClick={publish} title="Write this report to a Confluence page, with the same charts">
                  {!publishing && <BookOpen aria-hidden="true" />}{published ? 'Published, update again' : 'Publish to Confluence'}
                </Button>
              </span>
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
          {tab === 'overview' && <Overview data={data} site={site} filter={projectFilter} />}
        </main>
      </div>
    </TooltipProvider>
  );
}
