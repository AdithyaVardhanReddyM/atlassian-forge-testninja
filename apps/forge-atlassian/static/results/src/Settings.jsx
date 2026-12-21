// TestNinja settings (Jira settings > Apps > TestNinja, site admins only).
//
// Layout: a sidebar (the app, "Check my setup" and the sections in groups) beside the page, which
//         uses the full width: the last 14 days on this site, then the open section. On a narrow
//         frame the sidebar folds into a header with the sections in one scrolling row.
// Tabs:   Test accounts (sign-in passes), Code hosts (Bitbucket, GitHub, Vercel), Previews, Mobile apps
//         (phones, the build step, builds), Page checks (visual changes, accessibility), Rules
//         (approvals, standing checks), Presets, Agent, Confluence, Notifications (Slack, Teams,
//         Google Chat), Sample project. Also Places, AI checks and Design.
// Each tab loads its own data, so a slow call on one tab never holds up another.
import React, { useEffect, useRef, useState } from 'react';
import * as Tabs from '@radix-ui/react-tabs';
import { view } from '@forge/bridge';
import {
  Bell, BookOpen, Bot, Cpu, Earth, FlaskConical, MessagesSquare, GitBranch, Globe, Palette, PenTool, Scale, ScanEye, ShieldCheck, Smartphone, User,
} from 'lucide-react';
import { getGitHub, listAccounts, listWorkspaces } from './api.js';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { TooltipProvider } from '@/components/ui/overlays';
import { NinjaMark, StatusMark } from '@/components/kit';
import Overview from './settings/Overview.jsx';
import Accounts from './settings/Accounts.jsx';
import Hosts from './settings/Hosts.jsx';
import Previews from './settings/Previews.jsx';
import Agent from './settings/Agent.jsx';
import Sample from './settings/Sample.jsx';
import Rules from './settings/Rules.jsx';
import Presets from './settings/Presets.jsx';
import Confluence from './settings/Confluence.jsx';
import Mobile from './settings/Mobile.jsx';
import Checks from './settings/Checks.jsx';
import DesignSettings from './settings/Design.jsx';
import Places from './settings/Places.jsx';
import AiLimits from './settings/AiLimits.jsx';
import AiModel from './settings/AiModel.jsx';
import Notifications from './settings/Notifications.jsx';

export default function Settings() {
  const [tab, setTab] = useState('accounts');
  const [accounts, setAccounts] = useState(null);
  const [hostsOk, setHostsOk] = useState(null);
  const [previewProblems, setPreviewProblems] = useState(null);
  const [checkRequest, setCheckRequest] = useState(0);

  // A tab in the page's address (/hosts, /sample…) opens it: the TestNinja page's welcome links
  // here.
  useEffect(() => {
    try {
      view.createHistory?.().then((h) => {
        const first = (h.location?.pathname || '').split('/').filter(Boolean)[0];
        if (first) setTab(first);
      }).catch(() => {});
    } catch { /* outside Jira */ }
  }, []);

  // Small status marks on the tabs: account count, whether a workspace is connected.
  useEffect(() => {
    listAccounts().then((r) => setAccounts(r.accounts)).catch(() => {});
    Promise.allSettled([listWorkspaces(), getGitHub()]).then(([bb, gh]) => setHostsOk(
      (bb.status === 'fulfilled' && bb.value.workspaces.some((w) => w.linked))
      || (gh.status === 'fulfilled' && gh.value.installations.length > 0)));
  }, []);

  const checkSetup = () => { setTab('previews'); setCheckRequest((n) => n + 1); };
  const failing = accounts?.filter((a) => a.lastLoginError && (!a.lastLoginOkAt || new Date(a.lastCheckedAt) > new Date(a.lastLoginOkAt))).length || 0;

  // The sections, grouped the way an admin sets TestNinja up: connect it, decide how it tests,
  // how it fits the team's workflow, and where results go.
  const groups = [
    { label: 'Connect', items: [
      { value: 'accounts', label: 'Test accounts', Icon: User,
        extra: accounts?.length ? <Count n={accounts.length} danger={failing > 0} title={failing ? `${failing} cannot sign in` : undefined} /> : null },
      { value: 'hosts', label: 'Code hosts', Icon: GitBranch,
        extra: hostsOk ? <StatusMark tone="success" size={14} label="Connected" /> : null },
      { value: 'previews', label: 'Previews', Icon: Globe,
        extra: previewProblems ? <StatusMark tone="warning" size={14} label={`${previewProblems} pull requests need setup`} /> : null },
      { value: 'mobile', label: 'Mobile', Icon: Smartphone },
    ] },
    { label: 'How it tests', items: [
      { value: 'model', label: 'AI model', Icon: Cpu },
      { value: 'places', label: 'Places', Icon: Earth },
      { value: 'checks', label: 'Page checks', Icon: ScanEye },
      { value: 'ai', label: 'AI checks', Icon: MessagesSquare },
      { value: 'design', label: 'Design', Icon: PenTool },
      { value: 'presets', label: 'Presets', Icon: Palette },
    ] },
    { label: 'Workflow', items: [
      { value: 'rules', label: 'Rules', Icon: Scale },
      { value: 'agent', label: 'Agent', Icon: Bot },
    ] },
    { label: 'Share results', items: [
      { value: 'confluence', label: 'Confluence', Icon: BookOpen },
      { value: 'notifications', label: 'Notifications', Icon: Bell },
    ] },
    { label: 'Try it', items: [
      { value: 'sample', label: 'Sample project', Icon: FlaskConical },
    ] },
  ];

  // Wide enough for the sidebar? Below that the sections become one scrolling row under the
  // header, and arrow keys follow the row.
  const root = useRef(null);
  const [wide, setWide] = useState(true);
  const tabRow = useRef(null);
  const [more, setMore] = useState(false);
  const measure = () => {
    const el = tabRow.current;
    if (el) setMore(el.scrollLeft + el.clientWidth < el.scrollWidth - 2);
  };
  useEffect(() => {
    const ro = new ResizeObserver(() => {
      if (root.current) setWide(root.current.clientWidth >= 768);
      measure();
    });
    if (root.current) ro.observe(root.current);
    if (tabRow.current) ro.observe(tabRow.current);
    return () => ro.disconnect();
  }, []);

  const fade = !wide && more
    ? { maskImage: 'linear-gradient(to right, black calc(100% - 48px), transparent)', WebkitMaskImage: 'linear-gradient(to right, black calc(100% - 48px), transparent)' }
    : undefined;

  return (
    <TooltipProvider>
      <Tabs.Root ref={root} value={tab} onValueChange={setTab} orientation={wide ? 'vertical' : 'horizontal'}
        className="@container min-h-screen bg-bg text-fg">
        <div className="flex min-h-screen flex-col @3xl:flex-row">
          <aside className="border-b border-line px-5 pt-5 @3xl:w-[248px] @3xl:shrink-0 @3xl:border-b-0 @3xl:border-r @3xl:px-3 @3xl:pb-6">
            <div className="flex items-center gap-3 @3xl:px-2">
              <NinjaMark size={36} />
              <div className="min-w-0 flex-1">
                <h1 className="m-0 text-lg font-bold leading-6 tracking-[-0.01em]">Settings</h1>
                <p className="m-0 text-xs leading-4 text-muted">For everyone on this site</p>
              </div>
              <Button size="sm" onClick={checkSetup} className="@3xl:hidden"><ShieldCheck aria-hidden="true" />Check my setup</Button>
            </div>
            <Button onClick={checkSetup} className="mt-4 hidden w-full @3xl:inline-flex"><ShieldCheck aria-hidden="true" />Check my setup</Button>
            <Tabs.List ref={tabRow} aria-label="Settings sections" onScroll={measure} style={fade}
              className="-mb-px mt-3 flex overflow-x-auto [scrollbar-width:none] @3xl:mb-0 @3xl:mt-5 @3xl:flex-col @3xl:gap-4 @3xl:overflow-visible [&::-webkit-scrollbar]:hidden">
              {groups.map((g) => (
                <div key={g.label} role="presentation" className="contents @3xl:flex @3xl:flex-col @3xl:gap-px">
                  <span aria-hidden="true" className="hidden px-2.5 pb-1 text-[11px] font-semibold uppercase leading-4 tracking-[0.06em] text-faint @3xl:block">{g.label}</span>
                  {g.items.map((t) => (
                    <Tabs.Trigger key={t.value} value={t.value}
                      className={cn(
                        'group inline-flex shrink-0 items-center gap-2 whitespace-nowrap border-0 bg-transparent text-[13px] font-medium text-muted transition-colors duration-150 hover:text-fg focus-visible:outline-offset-[-2px] [&>svg:first-child]:size-4',
                        // Narrow: underlined tabs in a row.
                        'rounded-t-md border-b-2 border-solid border-transparent px-1.5 py-2.5 data-[state=active]:border-accent data-[state=active]:font-semibold data-[state=active]:text-fg',
                        // Wide: a sidebar list, the open section on a grey row.
                        '@3xl:h-9 @3xl:w-full @3xl:rounded-lg @3xl:border-b-0 @3xl:px-2.5 @3xl:py-0 @3xl:text-fg-2 @3xl:hover:bg-muted-bg @3xl:data-[state=active]:bg-muted-bg @3xl:data-[state=active]:text-fg @3xl:data-[state=active]:[&>svg:first-child]:text-accent',
                      )}>
                      <t.Icon aria-hidden="true" />
                      <span className="@3xl:flex-1 @3xl:text-left">{t.label}</span>
                      {t.extra}
                    </Tabs.Trigger>
                  ))}
                </div>
              ))}
            </Tabs.List>
          </aside>
          <main className="min-w-0 flex-1 px-5 py-6 @3xl:px-8 @3xl:py-7 @7xl:px-10">
            <Overview onTrySample={() => setTab('sample')} />
            <div className="mt-8">
              <Tabs.Content value="accounts" className="outline-none"><Accounts accounts={accounts} setAccounts={setAccounts} /></Tabs.Content>
              <Tabs.Content value="hosts" className="outline-none"><Hosts onChange={setHostsOk} /></Tabs.Content>
              <Tabs.Content value="previews" className="outline-none" forceMount hidden={tab !== 'previews'}>
                <Previews active={tab === 'previews'} checkRequest={checkRequest} onProblems={setPreviewProblems} />
              </Tabs.Content>
              <Tabs.Content value="mobile" className="outline-none"><Mobile onOpenPreviews={() => setTab('previews')} /></Tabs.Content>
              <Tabs.Content value="model" className="outline-none"><AiModel /></Tabs.Content>
              <Tabs.Content value="places" className="outline-none"><Places /></Tabs.Content>
              <Tabs.Content value="checks" className="outline-none"><Checks /></Tabs.Content>
              <Tabs.Content value="ai" className="outline-none"><AiLimits /></Tabs.Content>
              <Tabs.Content value="design" className="outline-none"><DesignSettings /></Tabs.Content>
              <Tabs.Content value="rules" className="outline-none"><Rules /></Tabs.Content>
              <Tabs.Content value="presets" className="outline-none"><Presets /></Tabs.Content>
              <Tabs.Content value="agent" className="outline-none"><Agent /></Tabs.Content>
              <Tabs.Content value="confluence" className="outline-none"><Confluence /></Tabs.Content>
              <Tabs.Content value="notifications" className="outline-none"><Notifications /></Tabs.Content>
              <Tabs.Content value="sample" className="outline-none"><Sample onLoaded={setAccounts} /></Tabs.Content>
            </div>
          </main>
        </div>
      </Tabs.Root>
    </TooltipProvider>
  );
}

function Count({ n, danger, title }) {
  return (
    <span title={title} className={cn('inline-flex h-5 min-w-5 items-center justify-center rounded-full px-1.5 text-xs font-semibold',
      danger ? 'bg-danger-soft text-danger-text' : 'bg-muted-bg text-fg-2')}>{n}</span>
  );
}
