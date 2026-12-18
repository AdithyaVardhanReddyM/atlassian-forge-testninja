// TestNinja settings (Jira settings > Apps > TestNinja, site admins only).
//
// Header: the app, a "Check my setup" shortcut and the last 14 days on this site.
// Tabs:   Test accounts (sign-in passes), Code hosts (Bitbucket, GitHub, Vercel), Previews, Mobile apps
//         (phones, the build step, builds), Page checks (visual changes, accessibility), Rules
//         (approvals, standing checks), Presets, Agent, Confluence, Notifications (Slack, Teams,
//         Google Chat), Sample project. Also Places, AI checks and Design.
// Each tab loads its own data, so a slow call on one tab never holds up another.
import React, { useEffect, useRef, useState } from 'react';
import * as Tabs from '@radix-ui/react-tabs';
import { view } from '@forge/bridge';
import {
  Bell, BookOpen, Bot, Earth, FlaskConical, MessagesSquare, GitBranch, Globe, Palette, PenTool, Scale, ScanEye, ShieldCheck, Smartphone, User,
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

  const tabs = [
    { value: 'accounts', label: 'Test accounts', Icon: User,
      extra: accounts?.length ? <Count n={accounts.length} danger={failing > 0} title={failing ? `${failing} cannot sign in` : undefined} /> : null },
    { value: 'hosts', label: 'Code hosts', Icon: GitBranch,
      extra: hostsOk ? <StatusMark tone="success" size={14} label="Connected" /> : null },
    { value: 'previews', label: 'Previews', Icon: Globe,
      extra: previewProblems ? <StatusMark tone="warning" size={14} label={`${previewProblems} pull requests need setup`} /> : null },
    { value: 'mobile', label: 'Mobile', Icon: Smartphone },
    { value: 'places', label: 'Places', Icon: Earth },
    { value: 'checks', label: 'Page checks', Icon: ScanEye },
    { value: 'ai', label: 'AI checks', Icon: MessagesSquare },
    { value: 'design', label: 'Design', Icon: PenTool },
    { value: 'rules', label: 'Rules', Icon: Scale },
    { value: 'presets', label: 'Presets', Icon: Palette },
    { value: 'agent', label: 'Agent', Icon: Bot },
    { value: 'confluence', label: 'Confluence', Icon: BookOpen },
    { value: 'notifications', label: 'Notifications', Icon: Bell },
    { value: 'sample', label: 'Sample', Icon: FlaskConical },
  ];
  // When the sections don't all fit, the row fades at its edge, so the cut is plainly "more".
  const tabRow = useRef(null);
  const [more, setMore] = useState(false);
  const measure = () => {
    const el = tabRow.current;
    if (el) setMore(el.scrollLeft + el.clientWidth < el.scrollWidth - 2);
  };
  useEffect(() => {
    measure();
    const ro = new ResizeObserver(measure);
    if (tabRow.current) ro.observe(tabRow.current);
    return () => ro.disconnect();
  }, []);

  return (
    <TooltipProvider>
      <Tabs.Root value={tab} onValueChange={setTab} className="@container min-h-screen bg-bg text-fg">
        <header className="border-b border-line px-6 pt-7 @3xl:px-8">
          <div className="mx-auto max-w-[1040px]">
            <div className="flex flex-wrap items-center gap-3.5">
              <NinjaMark size={40} />
              <div className="min-w-[200px] flex-1">
                <h1 className="m-0 text-[22px] font-bold leading-7 tracking-[-0.015em]">Settings</h1>
                <p className="m-0 text-[13px] leading-[18px] text-muted">TestNinja for everyone on this Jira site</p>
              </div>
              <Button onClick={checkSetup}><ShieldCheck aria-hidden="true" />Check my setup</Button>
            </div>
            <Overview onTrySample={() => setTab('sample')} />
            <Tabs.List ref={tabRow} aria-label="Settings sections" onScroll={measure}
              className="-mb-px mt-3.5 flex overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
              style={more ? { maskImage: 'linear-gradient(to right, black calc(100% - 48px), transparent)', WebkitMaskImage: 'linear-gradient(to right, black calc(100% - 48px), transparent)' } : undefined}>
              {tabs.map((t) => (
                <Tabs.Trigger key={t.value} value={t.value}
                  className={cn('inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-t-md border-0 border-b-2 border-solid border-transparent bg-transparent px-1.5 py-2.5 text-[13px] font-medium text-muted transition-colors duration-150 hover:text-fg focus-visible:rounded-md focus-visible:outline-offset-[-2px]',
                    'data-[state=active]:border-accent data-[state=active]:font-semibold data-[state=active]:text-fg [&>svg:first-child]:size-4')}>
                  <t.Icon aria-hidden="true" />{t.label}{t.extra}
                </Tabs.Trigger>
              ))}
            </Tabs.List>
          </div>
        </header>
        <main className="px-6 py-8 @3xl:px-8">
          <div className="mx-auto max-w-[1040px]">
            <Tabs.Content value="accounts" className="outline-none"><Accounts accounts={accounts} setAccounts={setAccounts} /></Tabs.Content>
            <Tabs.Content value="hosts" className="outline-none"><Hosts onChange={setHostsOk} /></Tabs.Content>
            <Tabs.Content value="previews" className="outline-none" forceMount hidden={tab !== 'previews'}>
              <Previews active={tab === 'previews'} checkRequest={checkRequest} onProblems={setPreviewProblems} />
            </Tabs.Content>
            <Tabs.Content value="mobile" className="outline-none"><Mobile onOpenPreviews={() => setTab('previews')} /></Tabs.Content>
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
