// TestNinja results view on a Jira work item (issue panel and issue context).
//
// Ready    - nothing run yet: the criteria TestNinja found and the run settings.
// Run      - the top card (score ring, verdict, stats, actions; a moving border while it runs),
//            the pull request and its merge gate, the recording with chapter buttons, one row per
//            criterion (problems first, Expected and What happened side by side), evidence and
//            earlier runs.
// While a run is queued or running the view refreshes every 3 seconds.
//
// The layout adapts to its own width (container queries), so the same view works in the wide
// issue panel and the narrow details column.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { view } from '@forge/bridge';
import {
  ArrowDown, Check, Clock3, Eye, EyeOff, GitBranch, GitCommitHorizontal, GitPullRequest,
  Bot, Footprints, Globe, Hand, History as HistoryIcon, Layers, ListChecks, Lock, LockOpen, Monitor, MousePointerClick, Palette, Pencil, Pin, Play, RotateCw, UserRoundCheck,
  MonitorSmartphone, Smartphone, Square, SlidersHorizontal, Tablet, Target, User, Users,
} from 'lucide-react';
import { ChromeLogo, EdgeLogo, FirefoxLogo, HostLogo, SafariLogo } from '@/components/brands';
import { Flag, PlacePicker, PlaceTag, placeIn, slotOf, splitSlot } from '@/components/places';
import { askForCriteria, cancelRun, checkSpecPages, draftCriteria, getIssueState, getRun, githubSignIn, listBuilds, reviewPullRequest, startRun } from './api.js';
import Question from './panel/Question.jsx';
import CustomerReport from './panel/CustomerReport.jsx';
import SpecDrift from './panel/SpecDrift.jsx';
import { PersonCheck } from './panel/PersonCheck.jsx';
import {
  AndroidGlyph, AppleGlyph, BuildPicker, DevicePlayer, DeviceSelect, PLATFORMS, ResultsMatrix, buildName, deviceName, isPhone, onDevice,
} from './mobile/parts.jsx';
import Accessibility from './panel/Accessibility.jsx';
import Analysis from './panel/Analysis.jsx';
import ApiEvidence from './panel/ApiEvidence.jsx';
import Visual from './panel/Visual.jsx';
import Design from './panel/Design.jsx';
import Platforms from './panel/Platforms.jsx';
import Review from './panel/Review.jsx';
import AiChecks from './panel/AiChecks.jsx';
import Impact from './panel/Impact.jsx';
import RunCoverage from './panel/RunCoverage.jsx';
import LiveRun from './panel/LiveRun.jsx';
import Logs from './panel/Logs.jsx';
import CriterionActions, { CriterionNotes } from './panel/CriterionActions.jsx';
import { AddToPageCard, RunMenu, ShareCard } from './panel/RunActions.jsx';
import { useUserNames } from '@/lib/users';
import RichText, { shortUrl } from './RichText.jsx';
import { ago, clock, cn, duration, openLink, plural, secondsBetween } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Kbd, Textarea } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Tooltip, TooltipProvider } from '@/components/ui/overlays';
import {
  ACTIVE, Avatar, Beam, Message, NinjaMark, ScoreRing, Skeleton, Stat, STATUS, StatusMark, TONE_FILL, TONE_TEXT, verdictOf,
} from '@/components/kit';

export { verdictOf };

// Web screens test the preview in a browser; android and ios install the app build on a cloud
// Android emulator or iPhone simulator.
const SCREENS = [
  { value: 'desktop', label: 'Desktop', title: 'Chrome, 1440 × 900', Icon: Monitor },
  { value: 'tablet', label: 'Tablet', title: 'Chrome, 820 × 1180', Icon: Tablet },
  { value: 'phone', label: 'Phone', title: 'Chrome, 393 × 852', Icon: Smartphone },
  { value: 'firefox', label: 'Firefox', title: 'Desktop Firefox, 1440 × 900', Icon: FirefoxLogo, browser: true },
  { value: 'edge', label: 'Edge', title: 'Desktop Microsoft Edge, 1440 × 900', Icon: EdgeLogo, browser: true },
  { value: 'safari', label: 'Safari', title: 'Safari on a cloud iPhone (the real Safari)', Icon: SafariLogo, browser: true },
  { value: 'android', label: 'Android', title: 'The app build on a cloud Android emulator', Icon: AndroidGlyph, app: true },
  { value: 'ios', label: 'iPhone', title: 'The app build on a cloud iPhone simulator', Icon: AppleGlyph, app: true },
];
const WEB_SCREENS = SCREENS.filter((s) => !s.app && !s.browser);
const BROWSER_SCREENS = SCREENS.filter((s) => s.browser);
const APP_SCREENS = SCREENS.filter((s) => s.app);
// Screens Chrome tests, together in the run's main recording.
const isChrome = (screen) => ['desktop', 'tablet', 'phone'].includes(screen || 'desktop');
const screenInfo = (v) => SCREENS.find((s) => s.value === v) || SCREENS[0];
// A screen's heading in a run's step list: Chrome screens say Chrome, by size when there are several.
const stepScreens = (run) => {
  const chrome = runScreens(run).filter(isChrome).length;
  return (key) => {
    const { screen: v, place } = splitSlot(key);
    const info = isChrome(v)
      ? { label: chrome > 1 ? `Chrome ${screenInfo(v).label.toLowerCase()}` : 'Chrome', Icon: ChromeLogo }
      : screenInfo(v);
    const p = place && placeIn(run.placeInfo, place);
    return p ? { ...info, label: `${info.label} from ${p.name}` } : info;
  };
};
// A screen and place of a run ("desktop@de") as a column or recording title.
const slotInfo = (run) => {
  const oneScreen = runScreens(run).length === 1;
  return (key) => {
    const { screen, place } = splitSlot(key);
    const info = screenInfo(screen);
    const p = place && placeIn(run.placeInfo, place);
    if (!p) return info;
    const Icon = ({ className }) => <Flag country={p.country} className={className} />;
    return { ...info, label: oneScreen ? p.name : `${info.label} · ${p.name}`, title: `${info.title}, from ${p.label || p.name}`, Icon };
  };
};
const isProblem = (r) => r.status === 'failed' || r.status === 'could_not_verify';
// A run on several screens checks each criterion once per screen, so a result's position counts
// checks. `number` is the criterion's own number (the same on every screen), and every result
// has its screen.
function withNumbers(run) {
  const numbers = new Map();
  [...run.results].sort((a, b) => a.position - b.position).forEach((r) => {
    if (!numbers.has(r.criterion)) numbers.set(r.criterion, numbers.size + 1);
  });
  const first = runScreens(run)[0];
  return {
    ...run,
    results: run.results.map((r) => {
      const screen = r.screen || first;
      return { ...r, number: numbers.get(r.criterion), screen, slot: slotOf({ screen, place: r.place }), where: r.place ? placeIn(run.placeInfo, r.place) : null };
    }),
  };
}
// Runs that nobody started from this panel, and who or what asked for them.
const STARTED_BY = {
  agent: 'Asked of the TestNinja agent',
  workflow: 'Started when the work item changed status',
  comment: 'Asked for in a comment',
  mcp: 'Started by a coding agent',
  pr: 'Started by the pull request',
  bulk: 'Started with other work items',
  automation: 'Started by an automation rule',
  suite: 'Test suite run',
  schedule: 'Started on the suite’s schedule',
};
const runScreens = (run) => (run.screens?.length ? run.screens : [run.viewport || 'desktop']);

export default function App() {
  const [issueKey, setIssueKey] = useState(null);
  const [data, setData] = useState(null);
  const [pinned, setPinned] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (key) => {
    try {
      setData(await getIssueState(key));
      setError(null);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    view.getContext().then((ctx) => {
      const key = ctx?.extension?.issue?.key;
      setIssueKey(key);
      load(key);
    }).catch((err) => setError(err.message));
  }, [load]);

  const latest = data?.latestRun;
  const active = latest && ACTIVE.includes(latest.state);
  useEffect(() => {
    if (!active || !issueKey) return undefined;
    const id = setInterval(() => load(issueKey), 3000);
    return () => clearInterval(id);
  }, [active, issueKey, load]);
  // The failure analysis lands a few seconds after the run ends: look again until it has.
  useEffect(() => {
    if (active || !latest?.analysisPending || !issueKey) return undefined;
    const id = setTimeout(() => load(issueKey), 5000);
    return () => clearTimeout(id);
  }, [active, latest, issueKey, load]);

  const act = async (fn) => {
    setBusy(true);
    try {
      await fn();
      setError(null);
      await load(issueKey);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  const start = (payload) => act(async () => {
    setPinned(null);
    const res = await startRun({ issueKey, ...payload });
    setData((d) => ({ ...d, latestRun: res.run }));
  });
  const cancel = () => act(() => cancelRun(latest.id));
  const openRun = async (id) => {
    if (id === latest?.id) { setPinned(null); return; }
    try { setPinned((await getRun(id)).run); } catch (err) { setError(err.message); }
  };

  if (!data && !error) return <Shell><Loading /></Shell>;
  if (!data) {
    return (
      <Shell>
        <Message tone="danger" title="TestNinja could not load"
          action={<Button size="sm" onClick={() => { setError(null); load(issueKey); }}>Try again</Button>}>
          {error}
        </Message>
      </Shell>
    );
  }

  const site = (data.site || '').replace(/\/$/, '');
  // A Jira Service Management request: the customer report loop instead of acceptance criteria.
  if (data.customerReport) {
    return (
      <Shell>
        {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
        <CustomerReport data={data.customerReport} ticket={data.ticket} issueKey={issueKey} site={site} me={data.accountId}
          onChanged={() => load(issueKey)}
          renderRun={(run) => (
            <Run key={run.id} run={run} runNumber={1} runCount={1} ticket={data.ticket} accounts={[]} isLatest busy={false}
              onRun={() => {}} onCancel={() => cancelRun(run.id).then(() => load(issueKey))} site={site} me={data.accountId} readOnly />
          )} />
      </Shell>
    );
  }
  const shown = pinned || latest;
  const runs = [...(latest ? [latest] : []), ...(data.history || [])];
  const pullRequests = (data.pullRequests || []).map((pr) => (
    <PullRequestCard key={pr.id} pr={pr} me={data.accountId}
      onReviewed={(prs) => setData((d) => ({ ...d, pullRequests: prs }))} />
  ));
  return (
    <Shell>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {pinned && (
        <div className="flex items-center gap-2.5 rounded-[14px] border border-line px-4 py-2.5 text-[13px] text-fg-2">
          <HistoryIcon className="size-4 text-muted" aria-hidden="true" />
          <span className="flex-1">Viewing the run from {ago(pinned.createdAt)}</span>
          <Button variant="subtle" size="sm" onClick={() => setPinned(null)}>Back to latest</Button>
        </div>
      )}
      {data.question && <Question key={data.question.id} question={data.question} me={data.accountId} onDone={() => load(issueKey)} />}
      {data.customerRequest && (
        <Message tone="information" title={`Reported by a customer in ${data.customerRequest.requestKey}`}>
          When this bug’s pull request is tested, approved and merged, TestNinja notes it on the request and drafts the reply to the customer.
        </Message>
      )}
      {shown
        ? <Run key={shown.id} run={shown} runNumber={runs.length - runs.findIndex((r) => r.id === shown.id)} runCount={runs.length}
            ticket={data.ticket} accounts={data.accounts || []} places={data.places || []} isLatest={!pinned} busy={busy} onRun={start} onCancel={cancel} pullRequests={pullRequests}
            presets={data.presets || []} codingAgent={data.codingAgent} site={site} me={data.accountId}
            personChecks={data.personChecks || []} specFindings={data.specFindings || []}
            prOpen={(data.pullRequests || []).some((pr) => pr.state === 'open')} onChanged={() => load(issueKey)} />
        : <>{pullRequests}{!data.question && <Ready ticket={data.ticket} accounts={data.accounts || []} places={data.places || []} busy={busy} onRun={start} onAsked={() => load(issueKey)} />}</>}
      {issueKey && <AiChecks issueKey={issueKey} previewUrl={shown?.previewUrl || data.ticket?.previewUrl} />}
      {runs.length > 1 && <History runs={runs} current={shown?.id} onOpen={openRun} />}
    </Shell>
  );
}

function Shell({ children }) {
  return (
    <TooltipProvider>
      <div className="@container flex flex-col gap-4 px-1 pb-4 pt-1">{children}</div>
    </TooltipProvider>
  );
}

function Brand({ children, badge }) {
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <NinjaMark size={28} />
      <span className="font-bold">TestNinja</span>
      <span className="min-w-0 truncate text-[13px] text-muted">{children}</span>
      {badge && <Badge tone="neutral" size="sm" className="ml-auto">{badge}</Badge>}
    </div>
  );
}

function SectionTitle({ title, children }) {
  return (
    <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
      <h3 className="m-0 text-[17px] font-bold leading-6 tracking-[-0.01em]">{title}</h3>
      <span className="flex flex-wrap items-center gap-x-3 text-[13px] text-muted">{children}</span>
    </div>
  );
}

// ------------------------------------------------------------------ ready

function Ready({ ticket, accounts = [], busy, onRun, inline = false, onClose, initialAccount, initialScreens, initialBuilds, initialDevices, places = [], initialPlaces, onAsked }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(ticket.criteria.join('\n'));
  const [preview, setPreview] = useState(ticket.previewUrl || '');
  const [editPreview, setEditPreview] = useState(!ticket.previewUrl);
  const [screens, setScreens] = useState(initialScreens || ['desktop']);
  const [touched, setTouched] = useState(Boolean(initialScreens));
  // App builds this work item can test, the build picked for each phone, and the devices.
  const [catalog, setCatalog] = useState(null);
  const [picked, setPicked] = useState(initialBuilds || {});
  const [devices, setDevices] = useState(initialDevices || {});
  const web = screens.filter((v) => !isPhone(v));
  const sizes = screens.filter((v) => isChrome(v) && !isPhone(v));
  const browsers = screens.filter((v) => BROWSER_SCREENS.some((b) => b.value === v));
  const phones = screens.filter(isPhone);
  useEffect(() => {
    let live = true;
    listBuilds(ticket.key).then((res) => {
      if (!live) return;
      setCatalog(res);
      // Newest build per platform for this work item, unless one was picked already.
      setPicked((cur) => {
        const next = { ...cur };
        for (const p of ['android', 'ios']) {
          if (!next[p]) next[p] = res.builds.find((b) => b.platform === p && b.state === 'ready')?.id;
        }
        return next;
      });
      setDevices((cur) => ({ ...res.settings.devices, ...cur }));
      // A work item with app builds and no preview is a mobile app: start on its phones.
      const have = ['android', 'ios'].filter((p) => res.builds.some((b) => b.platform === p && b.state === 'ready'));
      if (!touched && !ticket.previewUrl && have.length) setScreens(have);
    }).catch(() => setCatalog({ builds: [], recent: [], settings: { devices: {} }, models: {}, osVersions: {} }));
    return () => { live = false; };
  }, [ticket.key]); // eslint-disable-line react-hooks/exhaustive-deps
  const setWeb = (v) => { setTouched(true); setScreens([...v, ...browsers, ...phones]); };
  const setBrowsers = (v) => { setTouched(true); setScreens([...sizes, ...v, ...phones]); };
  const setPhones = (v) => { setTouched(true); setScreens([...web, ...v]); };
  const addBuild = (b) => {
    setCatalog((c) => ({ ...c, builds: [b, ...(c?.builds || []).filter((x) => x.id !== b.id)] }));
    setPicked((cur) => ({ ...cur, [b.platform]: b.id }));
  };
  const [notes, setNotes] = useState('');
  const [from, setFrom] = useState(initialPlaces || []);
  const placed = screens.filter((v) => v !== 'safari' && !isPhone(v));
  const fallback = (accounts.find((a) => a.isDefault) || accounts[0])?.id || 'none';
  const [account, setAccount] = useState(initialAccount !== undefined ? (initialAccount || 'none') : fallback);

  const criteria = editing
    ? draft.split('\n').map((s) => s.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean)
    : ticket.criteria;
  const previewOk = /^https?:\/\/\S+\.\S+/.test(preview.trim());
  const buildsOk = phones.every((p) => picked[p]);
  const canRun = criteria.length > 0 && screens.length > 0 && (!web.length || previewOk) && buildsOk && !busy;

  const source = {
    section: 'From the Acceptance criteria section',
    gwt: 'From the Given / When / Then scenarios',
    all_lists: 'No Acceptance criteria heading, so these come from lists in the description. Check them first.',
    none: 'No acceptance criteria found. Add an Acceptance criteria heading with a list, or write them here.',
  }[ticket.source];
  const warn = ticket.guessed || ticket.source === 'none';
  const accountOptions = [
    ...accounts.map((a) => ({ value: a.id, label: a.label, hint: a.username, icon: <Avatar label={a.label} size={20} /> })),
    { value: 'none', label: 'Don’t sign in', icon: <span className="flex size-5 items-center justify-center rounded-full border border-dashed border-line-strong"><User className="size-3 text-muted" /></span> },
  ];

  return (
    <Card className="shadow-card">
      <div className="flex flex-col gap-4 p-5">
        {inline ? (
          <div className="flex items-center justify-between gap-3">
            <span className="text-[15px] font-semibold">New run</span>
            <Button variant="subtle" size="sm" onClick={onClose}>Cancel</Button>
          </div>
        ) : <Brand badge="Not tested yet">is ready to test this work item</Brand>}
        <div>
          <h2 className="m-0 text-[22px] font-extrabold leading-7 tracking-[-0.02em]">
            {criteria.length ? plural(criteria.length, 'acceptance criterion', 'acceptance criteria') : 'No criteria yet'}
          </h2>
          {source && !inline && (
            <p className={cn('mt-1 flex items-start gap-2 text-[13px] leading-5', warn ? 'text-warning-text' : 'text-muted')}>
              <StatusMark tone={warn ? 'warning' : 'success'} size={15} className="mt-0.5" />{source}
            </p>
          )}
        </div>

        {!editing && criteria.length > 0 && (
          <ol className="m-0 flex list-none flex-col gap-2.5 p-0">
            {criteria.map((c, i) => (
              <li key={i} className="flex items-start gap-3">
                <span className="mt-px flex size-6 shrink-0 items-center justify-center rounded-full border border-line text-xs font-semibold text-fg-2">{i + 1}</span>
                <RichText text={c} className="min-w-0 flex-1" />
              </li>
            ))}
          </ol>
        )}
        {(editing || criteria.length === 0) && (
          <Textarea rows={Math.max(4, draft.split('\n').length + 1)} value={draft} aria-label="Acceptance criteria, one per line"
            placeholder="One criterion per line" onChange={(e) => { setDraft(e.target.value); setEditing(true); }} />
        )}
        {ticket.source === 'none' && !inline && <SuggestCriteria ticket={ticket} draft={criteria}
          onDraft={(list) => { setDraft(list.join('\n')); setEditing(true); }} onAsked={onAsked} />}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {criteria.length > 0 && (
            <Button variant="link" size="sm" onClick={() => setEditing(!editing)}>
              <Pencil aria-hidden="true" />{editing ? 'Use the criteria from the description' : 'Edit for this run'}
            </Button>
          )}
          {ticket.outOfScope?.length > 0 && !inline && (
            <span className="flex items-center gap-1.5 text-[13px] text-muted"><EyeOff className="size-3.5" aria-hidden="true" />Out of scope: {ticket.outOfScope.join('; ')}</span>
          )}
        </div>
      </div>

      <div className="grid gap-4 border-t border-line p-5 @lg:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <span className="flex items-center gap-1.5 text-[13px] font-medium leading-5"><ChromeLogo className="size-3.5 text-fg-2" />Web in Chrome</span>
          <ToggleRow label="Web screens" value={sizes} onChange={setWeb} options={WEB_SCREENS} />
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] font-medium leading-5">Other browsers</span>
          <ToggleRow label="Other browsers" value={browsers} onChange={setBrowsers} options={BROWSER_SCREENS} />
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] font-medium leading-5">Mobile app</span>
          <ToggleRow label="Phones" value={phones} onChange={setPhones} options={APP_SCREENS} />
        </div>
        {phones.map((p) => (
          <div key={p} className="flex flex-col gap-2 @lg:col-span-2 @2xl:col-span-1">
            <span className="flex items-center justify-between gap-3 text-[13px] font-medium leading-5">
              {PLATFORMS[p].label} build
              {catalog?.models?.[p] && (
                <span className="w-[230px]">
                  <DeviceSelect platform={p} device={devices[p]} models={catalog.models[p]} osVersions={catalog.osVersions[p]}
                    onChange={(d) => setDevices((cur) => ({ ...cur, [p]: d }))} />
                </span>
              )}
            </span>
            {catalog ? (
              <BuildPicker platform={p} issueKey={ticket.key} builds={catalog.builds} recent={catalog.recent} value={picked[p]}
                onChange={(id) => setPicked((cur) => ({ ...cur, [p]: id }))} onAdded={addBuild} />
            ) : <Skeleton className="h-[58px] rounded-xl" />}
          </div>
        ))}
        {web.length > 0 && (
        <Field label="Preview">
          {editPreview ? (
            <Input value={preview} mono placeholder="https://your-branch.vercel.app" onChange={(e) => setPreview(e.target.value)} autoFocus={!ticket.previewUrl && !inline} />
          ) : (
            <div className="flex h-9 items-center gap-2 rounded-[10px] border border-line px-3">
              <Globe className="size-4 text-muted" aria-hidden="true" />
              <a href={preview} onClick={(e) => openLink(e, preview)} className="min-w-0 flex-1 truncate font-mono text-[13px] text-fg">{shortUrl(preview, 60)}</a>
              <Tooltip content="Change the preview address">
                <Button variant="subtle" size="icon-sm" className="-mr-2 size-7" aria-label="Change the preview address" onClick={() => setEditPreview(true)}><Pencil /></Button>
              </Tooltip>
            </div>
          )}
        </Field>
        )}
        {placed.length > 0 && places.length > 0 && (
          <Field label="Test from" hint={from.length > 1 ? `Each web check from ${from.length} places` : 'Country the app sees, with its language and time zone'}>
            <PlacePicker places={places} value={from} onChange={setFrom} />
          </Field>
        )}
        {accounts.length > 0 && (
          <Field label="Sign in as">
            <Select value={account} onValueChange={setAccount} options={accountOptions} />
          </Field>
        )}
        <Field label="Notes for the tester" optional>
          <Input value={notes} placeholder="For example: test as a signed-out visitor" onChange={(e) => setNotes(e.target.value)} />
        </Field>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-4">
        <span className="text-[13px] text-muted">
          {phones.length && web.length ? 'Real browsers and cloud phones, all screen recorded. ' : phones.length ? 'Cloud phones running your build, screen recorded. ' : browsers.length ? 'Real browsers, each screen recorded. ' : 'Real browser, screen recorded. '}
          {browsers.length || phones.length > 1 ? 'Browsers and phones test at the same time; watch them live.' : screens.length > 1 ? `Each criterion on ${screens.length} screens.` : 'Usually 1 to 3 minutes; watch it live.'}
        </span>
        <Button variant="primary" size={inline ? 'md' : 'lg'} loading={busy} disabled={!canRun}
          onClick={() => onRun({
            mode: 'run', previewUrl: web.length ? preview.trim() : undefined, viewport: screens[0], screens, steering: notes.trim() || undefined,
            criteria: editing ? criteria : undefined, testAccountId: accounts.length ? account : undefined,
            places: placed.length ? from : undefined,
            builds: phones.length ? Object.fromEntries(phones.map((p) => [p, picked[p]])) : undefined,
            devices: phones.length ? Object.fromEntries(phones.map((p) => [p, devices[p]]).filter(([, d]) => d)) : undefined,
          })}>
          {!busy && <Play aria-hidden="true" />}{busy ? 'Starting' : 'Run test'}
        </Button>
      </div>
    </Card>
  );
}

// Pill toggles like MultiSegmented, but every option may be off (a run can be web or phones only).
// No acceptance criteria: let TestNinja draft them from the work item and its linked pages, or
// post the draft on the work item for the assignee to confirm (the run starts on their answer).
function SuggestCriteria({ ticket, draft, onDraft, onAsked }) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [asked, setAsked] = useState(false);
  const who = ticket.assignee?.name || ticket.reporter?.name;
  const act = async (name, fn) => {
    setBusy(name);
    try { await fn(); setError(null); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" loading={busy === 'draft'} onClick={() => act('draft', async () => onDraft((await draftCriteria(ticket.key)).criteria))}>
          {busy !== 'draft' && <ListChecks aria-hidden="true" />}Suggest criteria
        </Button>
        {who && (
          <Button size="sm" variant="subtle" loading={busy === 'ask'} disabled={asked}
            onClick={() => act('ask', async () => { await askForCriteria(ticket.key, draft.length ? draft : null); setAsked(true); onAsked?.(); })}>
            {busy !== 'ask' && <UserRoundCheck aria-hidden="true" />}{asked ? `Asked ${who}` : `Ask ${who} to confirm`}
          </Button>
        )}
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
    </div>
  );
}

function ToggleRow({ label, value, onChange, options }) {
  return (
    <div role="group" aria-label={label} className="inline-flex gap-0.5 self-start rounded-[10px] bg-muted-bg p-[3px]">
      {options.map((o) => {
        const on = value.includes(o.value);
        return (
          <button key={o.value} type="button" aria-pressed={on} title={o.title}
            onClick={() => onChange(options.map((x) => x.value).filter((x) => (x === o.value ? !on : value.includes(x))))}
            className={cn('inline-flex h-[30px] items-center gap-1.5 rounded-lg border-0 px-3 text-[13px] font-medium transition-colors duration-150 [&_svg]:size-3.5',
              on ? 'bg-surface font-semibold text-fg shadow-[0_1px_2px_rgba(30,31,33,0.14)] dark:bg-line-strong' : 'bg-transparent text-muted hover:text-fg')}>
            <o.Icon aria-hidden="true" />{o.label}
          </button>
        );
      })}
    </div>
  );
}

// ------------------------------------------------------------------ run

const normText = (t) => (t || '').trim().toLowerCase().replace(/\s+/g, ' ');

export function Run({ run: given, runNumber, runCount, ticket, accounts, places = [], isLatest, busy, onRun, onCancel, pullRequests, presets, codingAgent, site, me, prOpen, onChanged, readOnly = false, personChecks = [], specFindings = [] }) {
  const run = useMemo(() => withNumbers(given), [given]);
  const waitingForPerson = run.results.filter((r) => r.byPerson && r.status === 'could_not_verify').length;
  const assigneeOf = (r) => personChecks.find((pc) => normText(pc.criterion) === normText(r.criterion))?.assignee || null;
  const [specChecking, setSpecChecking] = useState(false);
  const checkSpec = async () => {
    setSpecChecking(true);
    try {
      await checkSpecPages(run.id);
      // The pages are read in the background: look again while it works.
      for (const wait of [15000, 15000, 20000]) {
        await new Promise((ok) => { setTimeout(ok, wait); });
        onChanged?.();
      }
    } catch (e) {
      window.alert?.(e.message);
    } finally { setSpecChecking(false); }
  };
  const [sharing, setSharing] = useState(false);
  const [addingPage, setAddingPage] = useState(false);
  const active = ACTIVE.includes(run.state);
  const ev = run.evidence || {};
  const total = run.results.length;
  const done = total - run.counts.pending;
  const passed = run.counts.passed + run.counts.overridden;
  const [setup, setSetup] = useState(false);
  const [playing, setPlaying] = useState(null);
  const [focus, setFocus] = useState(null);
  const player = useRef(null);
  const phonePlayer = useRef(null);
  const browserPlayers = useRef({});
  const phoneRecordings = (ev.deviceRecordings || []).filter((rec) => rec.url);
  const browserRecordings = (ev.browserRecordings || []).filter((rec) => rec.url);
  // With places, each browser from each place has its own recording; the main one is Chrome's
  // from the run's first place.
  const mainPlace = (run.places || []).find((p) => run.results.some((r) => isChrome(r.screen) && r.place === p)) || null;
  const engineOf = (screen) => (isChrome(screen) ? 'chrome' : screen);
  const recKey = (rec) => (rec.place ? `${rec.screen}@${rec.place}` : rec.screen);
  const isMain = (screen, place) => isChrome(screen) && (place || null) === mainPlace;
  const playerFor = (screen, place) => (isMain(screen, place) ? player.current
    : browserPlayers.current[recKey({ screen: engineOf(screen), place })]);
  const onVideo = (r) => r.startedAt != null && (onDevice(r.screen)
    ? phoneRecordings.some((rec) => rec.screen === r.screen)
    : isMain(r.screen, r.place) ? Boolean(ev.recordingUrl)
      : browserRecordings.some((rec) => recKey(rec) === recKey({ screen: engineOf(r.screen), place: r.place })));
  const rows = useRef({});
  const current = active ? run.results.find((r) => r.status === 'pending')?.position : null;

  // Problems first once the run is over; in order while it runs.
  const ordered = useMemo(() => (active ? run.results
    : [...run.results].sort((a, b) => Number(isProblem(b)) - Number(isProblem(a)) || a.position - b.position)), [run.results, active]);

  const jump = (r, fromPlayer) => {
    if (!r) return;
    setFocus(r.position);
    if (!fromPlayer && r.startedAt != null && onDevice(r.screen) && phonePlayer.current) {
      phonePlayer.current.seek(r);              // shows both phones at this criterion
      return;
    }
    if (!fromPlayer && r.startedAt != null) playerFor(r.screen, r.place)?.seek(r.startedAt);
    rows.current[r.position]?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  };
  // A moment in a log or the step list: the recording of that screen, at that time.
  const seek = ({ at, screen: key }) => {
    if (at == null) return;
    const { screen, place } = splitSlot(key || '');
    if (onDevice(screen) && phonePlayer.current) {
      const r = run.results.find((x) => x.screen === screen && x.startedAt != null && at >= x.startedAt - 1 && at <= x.judgedAt + 1);
      if (r) phonePlayer.current.seek(r);
      return;
    }
    const target = playerFor(screen, place);
    target?.seek(Math.max(0, at - 0.5));
    target?.reveal?.();
  };
  const firstProblem = ordered.find(isProblem);
  const slots = useMemo(() => [...new Set([...run.results].sort((a, b) => a.position - b.position).map((r) => r.slot))]
    .sort((a, b) => runScreens(run).indexOf(splitSlot(a).screen) - runScreens(run).indexOf(splitSlot(b).screen)), [run]);

  return (
    <section className="flex flex-col gap-4">
      <RunHero run={run} runNumber={runNumber} runCount={runCount} isLatest={isLatest} busy={busy} current={current}
        done={done} passed={passed} total={total} setup={setup} onSetup={() => setSetup(!setup)}
        onRun={onRun} onCancel={onCancel} onPick={jump} onJump={firstProblem ? () => jump(firstProblem) : null}
        presets={presets} onShare={() => setSharing(true)} onAddToPage={() => setAddingPage(true)} site={site} readOnly={readOnly}
        onCheckSpec={!readOnly && isLatest ? checkSpec : null} />
      {active && <LiveRun run={run} screenOf={stepScreens(run)} />}
      {sharing && <ShareCard run={run} issueKey={run.issueKey} onClose={() => setSharing(false)} />}
      {addingPage && <AddToPageCard run={run} issueKey={run.issueKey} onClose={() => setAddingPage(false)} />}

      {run.outdated && <Message tone="information" title="Outdated">A newer commit was pushed after this run. Its results no longer count for approval.</Message>}
      {run.steering && run.trigger !== 'baseline' && (
        <Message tone="information" title={STARTED_BY[run.trigger] || 'Instructions for the tester'}>{run.steering}</Message>
      )}
      <MainCheck check={run.mainCheck} results={run.results} />
      {pullRequests}

      {setup && isLatest && !active && (
        <Ready inline ticket={{ ...ticket, previewUrl: run.previewUrl }} accounts={accounts} initialAccount={run.testAccountId}
          initialScreens={runScreens(run)} initialDevices={run.devices || undefined}
          places={places} initialPlaces={run.places || []}
          initialBuilds={run.builds ? Object.fromEntries(Object.entries(run.builds).map(([k, b]) => [k, b.id])) : undefined}
          busy={busy} onClose={() => setSetup(false)} onRun={(p) => { setSetup(false); onRun(p); }} />
      )}
      {run.error && <Message tone="danger" title="The run stopped">{run.error}</Message>}
      {ev.agentNotes && <Message tone="warning" title="Note from the tester">{ev.agentNotes}</Message>}

      {phoneRecordings.length > 0 && (
        <DevicePlayer ref={phonePlayer} recordings={phoneRecordings} results={run.results} devices={run.devices}
          playing={playing} onPlaying={setPlaying} onPick={jump} />
      )}
      {(ev.places || []).filter((p) => p.problem).map((p) => (
        <Message key={p.id} tone="warning" title={`${placeIn(run.placeInfo, p.id)?.name || p.label || p.id}: ${p.ok ? 'seen elsewhere' : 'not reached'}`}>{p.problem}</Message>
      ))}
      {ev.recordingUrl && <Recording ref={player} ev={ev} icon={ChromeLogo}
        title={mainPlace ? `Chrome from ${placeIn(run.placeInfo, mainPlace)?.name}` : browserRecordings.length ? 'Chrome' : null}
        results={run.results.filter((r) => isMain(r.screen, r.place))} playing={playing} onPlaying={setPlaying} onPick={jump} />}
      {browserRecordings.map((rec) => (
        <Recording key={recKey(rec)} ref={(el) => { browserPlayers.current[recKey(rec)] = el; }} title={rec.device || screenInfo(rec.screen).label}
          icon={rec.screen === 'chrome' ? ChromeLogo : screenInfo(rec.screen).Icon}
          ev={{ recordingUrl: rec.url, recordingSeconds: rec.seconds }}
          results={run.results.filter((r) => engineOf(r.screen) === rec.screen && (r.place || null) === (rec.place || null))}
          playing={playing} onPlaying={setPlaying} onPick={jump} />
      ))}
      {slots.length > 1 && run.results.length > 0 && (
        <>
          <SectionTitle title={run.places?.length ? (runScreens(run).length > 1 ? 'By place and screen' : 'By place') : 'By screen and device'}>
            {run.places?.length && runScreens(run).length === 1 ? `Each criterion from ${run.places.length} places` : `${slots.length} places, each criterion on every one`}
          </SectionTitle>
          <ResultsMatrix results={run.results} screens={slots} screenInfo={slotInfo(run)} onPick={jump} />
        </>
      )}

      <SectionTitle title="Acceptance criteria">
        {active ? `${done} of ${total} checked` : (
          <>
            {passed > 0 && <span className="font-semibold text-success-text">{passed} passed</span>}
            {run.counts.failed > 0 && <span className="font-semibold text-danger-text">{run.counts.failed} failed</span>}
            {run.counts.could_not_verify - waitingForPerson > 0 && <span className="font-semibold text-warning-text">{run.counts.could_not_verify - waitingForPerson} could not verify</span>}
            {waitingForPerson > 0 && <span className="font-semibold text-warning-text">{waitingForPerson} waiting for a person</span>}
          </>
        )}
      </SectionTitle>
      <ol className="m-0 flex list-none flex-col gap-2 p-0">
        {ordered.map((r) => (
          <Criterion key={r.position} r={r} live={active} current={r.position === current} branch={run.mainCheck?.branch}
            runId={run.id} analysisPending={Boolean(run.analysisPending)} onSeek={seek} assignee={assigneeOf(r)}
            run={readOnly ? null : { ...run, prOpen }} isLatest={isLatest} codingAgent={codingAgent} site={site} me={me} onChanged={onChanged}
            showScreen={runScreens(run).length > 1 || runScreens(run)[0] !== 'desktop'}
            highlighted={r.position === playing || r.position === focus}
            refFn={(el) => { rows.current[r.position] = el; }}
            onJump={onVideo(r) ? () => jump(r) : null} />
        ))}
      </ol>

      {!active && <SpecDrift findings={specFindings} checking={specChecking} readOnly={readOnly} onChanged={onChanged} />}
      {run.impact && <Impact impact={run.impact} results={run.results} />}
      {!active && run.coverage && <RunCoverage coverage={run.coverage} />}
      {!active && run.pageChecks && (
        <div id="tn-page-checks" className="flex scroll-mt-4 flex-col gap-4">
          <Visual data={run.pageChecks} me={me} readOnly={readOnly} onChange={onChanged} />
          <Accessibility data={run.pageChecks} readOnly={readOnly} />
        </div>
      )}
      {!active && run.reviews && <Review data={run.reviews} category="ui" placeInfo={run.placeInfo} issueKey={run.issueKey} readOnly={readOnly} onChange={onChanged} />}
      {!active && run.reviews && <Review data={run.reviews} category="l10n" placeInfo={run.placeInfo} issueKey={run.issueKey} readOnly={readOnly} onChange={onChanged} />}
      {!active && run.designChecks?.length > 0 && <Design checks={run.designChecks} me={me} readOnly={readOnly} onChange={onChanged} />}
      {!active && run.platformChecks?.length > 0 && <Platforms checks={run.platformChecks} readOnly={readOnly} />}
      {!active && <Logs run={run} ev={ev} web={runScreens(run).some((v) => !onDevice(v))} phones={runScreens(run).filter(isPhone)} onSeek={seek} screenOf={stepScreens(run)} />}
    </section>
  );
}

// Under the verdict: what the page checks found that a reviewer should look at, even when every
// criterion passed. Quiet text, the counts in the danger colour, a link down to the sections.
function PageCheckNote({ summary }) {
  const a = summary?.a11y || {};
  const v = summary?.visual || {};
  const fresh = a.new || 0;
  const bad = (a.newBySeverity?.critical || 0) + (a.newBySeverity?.serious || 0);
  const looks = (v.unexplained || 0) + (v.unreviewed || 0) + (v.rejected || 0);
  if (!fresh && !looks) return null;
  const go = () => document.getElementById('tn-page-checks')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  return (
    <p className="m-0 text-[13px] leading-5 text-fg-2">
      {fresh > 0 && <><strong className="font-semibold text-danger-text">{plural(fresh, 'new accessibility issue')}</strong>{bad ? ` (${bad} critical or serious)` : ''}</>}
      {fresh > 0 && looks > 0 && ' and '}
      {looks > 0 && <><strong className="font-semibold text-danger-text">{plural(looks, 'visual change')}</strong> to look at</>}
      {' '}in this change.{' '}
      <button type="button" onClick={go} className="border-0 bg-transparent p-0 font-semibold text-link hover:underline">Show them</button>
    </p>
  );
}

function RunHero({ run, runNumber, runCount, isLatest, busy, current, done, passed, total, setup, onSetup, onRun, onCancel, onPick, onJump, presets, onShare, onAddToPage, site, readOnly, onCheckSpec }) {
  const active = ACTIVE.includes(run.state);
  const verdict = verdictOf(run);
  const problems = run.counts.failed + run.counts.could_not_verify;
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  const elapsed = active ? secondsBetween(run.startedAt || run.createdAt, new Date(now).toISOString())
    : secondsBetween(run.startedAt || run.createdAt, run.finishedAt);
  const screenList = runScreens(run).map(screenInfo);
  const onlyPhones = screenList.every((s) => s.app);
  const titleOf = (s) => (s.app ? deviceName(s.value, run.devices?.[s.value]) : `${s.label} ${s.title}`);
  const screen = screenList.length > 1
    ? { Icon: onlyPhones ? Smartphone : MonitorSmartphone, label: screenList.map((s) => s.label).join(', '), title: screenList.map(titleOf).join(' · ') }
    : { ...screenList[0], title: titleOf(screenList[0]) };
  const subject = run.pullRequest ? `pull request #${run.pullRequest}` : run.suiteId ? 'the suite' : 'this work item';
  const currentRow = run.results.find((r) => r.position === current);

  return (
    <Beam on={active}>
      <Card className="overflow-hidden shadow-card">
        <div className="flex flex-col gap-[18px] p-5 pb-[18px]">
          <Brand badge={runCount > 1 ? `Run ${runNumber} of ${runCount}` : 'First run'}>
            {active ? `is testing ${subject}` : `checked ${subject}`}
          </Brand>
          <div className="flex items-center gap-[22px]">
            <ScoreRing results={run.results} current={current} value={active ? done : passed} total={total}
              label={active ? 'checked' : 'passed'} onPick={onPick} />
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <span className={cn('text-[30px] font-extrabold leading-9 tracking-[-0.025em]', TONE_TEXT[verdict.tone])}>{verdict.label}</span>
              <div className="text-[15px] leading-[23px] text-fg-2">
                {active
                  ? (currentRow ? <>Checking criterion {current}{isPhone(currentRow.screen) ? ` on ${screenInfo(currentRow.screen).label}` : ''}: <RichText text={currentRow.title || currentRow.criterion} className="inline [&_p]:inline" /></>
                    : total > 0 && done >= total ? 'Every criterion is checked. Saving the recordings…'
                      : onlyPhones ? 'Starting the phones…' : 'Starting the browser…')
                  : <RichText text={run.summary} />}
              </div>
              {active && (
                <div className="mt-1 flex gap-1.5" aria-hidden="true">
                  {run.results.map((r) => (
                    <span key={r.position} className="h-1 w-7 rounded-full transition-colors duration-500"
                      style={{ background: r.status === 'pending' ? (r.position === current ? TONE_FILL.active : 'var(--tn-border)') : TONE_FILL[STATUS[r.status]?.tone] }} />
                  ))}
                </div>
              )}
              {!active && <PageCheckNote summary={run.pageChecks?.summary} />}
              {!active && onJump && (
                <button type="button" onClick={onJump}
                  className={cn('mt-1 inline-flex items-center gap-1.5 self-start border-0 bg-transparent p-0 text-[13px] font-semibold hover:underline', TONE_TEXT[verdict.tone])}>
                  Jump to the {problems === 1 ? (run.counts.failed ? 'failure' : 'problem') : 'first problem'}<ArrowDown className="size-3.5" aria-hidden="true" />
                </button>
              )}
            </div>
          </div>
        </div>

        <dl className="m-0 grid grid-cols-2 border-y border-line @xl:grid-cols-4 [&>div]:border-line [&>div]:px-[18px] [&>div]:py-3 [&>div:nth-child(odd)]:border-r @xl:[&>div:not(:last-child)]:border-r [&>div:nth-child(-n+2)]:border-b @xl:[&>div]:border-b-0">
          <Stat icon={<screen.Icon />} label={onlyPhones ? (screenList.length > 1 ? 'Devices' : 'Device') : screenList.length > 1 ? 'Screens' : 'Screen'}
            value={onlyPhones && screenList.length === 1 ? deviceName(screen.value, run.devices?.[screen.value]) : screen.label} title={screen.title} />
          <Stat icon={<Clock3 />} label="Duration" value={elapsed != null ? duration(elapsed) : '…'} />
          <Stat icon={<MousePointerClick />} label={screenList.some((s) => s.app) ? 'Actions' : 'Browser actions'} value={run.browserActions ?? '…'} />
          <Stat icon={<User />} label="Signed in as" value={run.testAccount || 'Not signed in'} />
        </dl>

        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {run.previewUrl && (
              <a href={run.previewUrl} onClick={(e) => openLink(e, run.previewUrl)}
                className="inline-flex h-7 min-w-0 items-center gap-1.5 rounded-lg border border-line px-2.5 text-[13px] text-fg hover:bg-muted-bg hover:no-underline">
                <Globe className="size-3.5 text-muted" aria-hidden="true" /><span className="truncate">{shortUrl(run.previewUrl, 34)}</span>
              </a>
            )}
            {Object.entries(run.builds || {}).map(([platform, b]) => {
              const P = PLATFORMS[platform];
              return (
                <Tooltip key={platform} content={`${P?.label} build${b.appId ? ` · ${b.appId}` : ''}`}>
                  <span className="inline-flex h-7 min-w-0 items-center gap-1.5 rounded-lg border border-line px-2.5 text-[13px] text-fg">
                    {P && <P.Glyph className="size-3.5 text-muted" />}<span className="truncate">{buildName(b)}</span>
                  </span>
                </Tooltip>
              );
            })}
            {run.commit && (
              <span className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line px-2.5 font-mono text-xs">
                <GitCommitHorizontal className="size-3.5 text-muted" aria-hidden="true" />{run.commit.slice(0, 7)}
              </span>
            )}
            {(run.placeInfo || []).map((p) => {
              const seen = (run.evidence?.places || []).find((x) => x.id === p.id);
              const tip = seen?.seen?.country ? `Websites saw this browser in ${seen.seen.country}${seen.seen.colo ? ` (Cloudflare ${seen.seen.colo})` : ''}, time zone ${p.timezone || 'unchanged'}, language ${p.locale || 'unchanged'}`
                : seen?.problem || `Tested from ${p.label || p.name}`;
              return (
                <Tooltip key={p.id} content={tip}>
                  <span className={cn('inline-flex h-7 items-center gap-1.5 rounded-lg border px-2.5 text-[13px]', seen?.problem ? 'border-warning text-warning-text' : 'border-line text-fg')}>
                    <Flag country={p.country} />{p.name}
                  </span>
                </Tooltip>
              );
            })}
            {run.preset?.name && (
              <span className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line px-2.5 text-[13px] text-fg-2">
                <Palette className="size-3.5 text-muted" aria-hidden="true" />{run.preset.name}
              </span>
            )}
            {STARTED_BY[run.trigger] && run.trigger !== 'pr' && (
              <span className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line px-2.5 text-[13px] text-fg-2">
                <Bot className="size-3.5 text-muted" aria-hidden="true" />{STARTED_BY[run.trigger]}
              </span>
            )}
            <span className="text-[13px] text-muted">{ago(run.createdAt)}</span>
          </div>
          {!isLatest && !active && !readOnly && (
            <RunMenu run={run} presets={[]} busy={busy} onRun={onRun} onShare={onShare} onAddToPage={onAddToPage} site={site} onCheckSpec={onCheckSpec} />
          )}
          {readOnly && active && onCancel && <Button disabled={busy} onClick={onCancel}><Square className="fill-current" aria-hidden="true" />Stop</Button>}
          {isLatest && !readOnly && (
            <div className="flex items-center gap-2">
              {!active && <RunMenu run={run} presets={presets} busy={busy} onRun={onRun} onShare={onShare} onAddToPage={onAddToPage} site={site} onCheckSpec={onCheckSpec} />}
              {active ? (
                <Button disabled={busy} onClick={onCancel}><Square className="fill-current" aria-hidden="true" />Stop</Button>
              ) : (
                <>
                  <Tooltip content="Change criteria, preview, screens, builds or account">
                    <Button size="icon" aria-label="Change setup" aria-expanded={setup} onClick={onSetup}
                      className={setup ? 'bg-muted-bg' : undefined}><SlidersHorizontal /></Button>
                  </Tooltip>
                  {problems > 0 && <Button disabled={busy} onClick={() => onRun({ mode: 'rerun_failed', viewport: run.viewport })}>Re-run {problems === 1 ? 'failed' : `${problems} failed`}</Button>}
                  <Button variant="primary" loading={busy} onClick={() => onRun({ mode: 'rerun', viewport: run.viewport })}>{!busy && <RotateCw aria-hidden="true" />}Re-run</Button>
                </>
              )}
            </div>
          )}
        </div>
      </Card>
    </Beam>
  );
}

// ------------------------------------------------------------------ pull request

// The pull request this work item is being built in: its merge status, and the review that
// unlocks the merge check. Approvals belong to one commit; a new commit needs a new review.
const PR_TONE = (pr) => (pr.state === 'merged' ? (pr.mergeAllowed ? 'success' : 'warning')
  : pr.state === 'declined' ? 'neutral'
  : pr.mergeAllowed ? 'success'
  : /Changes requested|did not finish|build failed/.test(pr.status) ? 'danger'
    : /Awaiting approval/.test(pr.status) ? 'warning'
      : /Testing|Queued/.test(pr.status) ? 'information' : 'neutral');

function PullRequestCard({ pr, me, onReviewed }) {
  const [mode, setMode] = useState(null); // 'approved' | 'changes_requested'
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [needsGitHub, setNeedsGitHub] = useState(false);
  const isAuthor = pr.authorAccountId && me && pr.authorAccountId === me;
  const check = pr.host === 'github' ? 'TestNinja check' : 'TestNinja merge check';
  const blockedAsAuthor = isAuthor && !pr.authorMayApprove;
  const canReview = pr.state === 'open' && /Awaiting approval|Approved|Changes requested/.test(pr.status);
  const tone = PR_TONE(pr);
  const short = pr.commit?.slice(0, 7);
  const gate = pr.state === 'merged'
    ? { label: 'Merged', text: pr.mergeAllowed ? `Commit ${short} was approved here before it merged.` : `Commit ${short} merged before anyone approved it here.` }
    : pr.state === 'declined'
      ? { label: 'Declined', text: 'This pull request was closed without merging.' }
      : pr.mergeAllowed
        ? { label: 'Merge allowed', text: `The ${check} passes for commit ${short}.` }
        : { label: 'Merge blocked', text: canReview ? `Approve commit ${short} to unlock the merge.` : `The ${check} passes once the current commit is approved here.` };
  const GateIcon = pr.mergeAllowed || pr.state === 'merged' ? LockOpen : Lock;

  const submit = async () => {
    setBusy(true);
    try {
      const res = await reviewPullRequest(pr.id, mode, reason.trim() || undefined);
      onReviewed(res.pullRequests);
      setMode(null);
      setReason('');
      setError(null);
      setNeedsGitHub(false);
    } catch (e) {
      setError(e.message);
      setNeedsGitHub(e.action === 'github_sign_in');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-[18px] py-4">
        <span className="hidden size-10 shrink-0 items-center justify-center rounded-xl border border-line text-info-text @sm:flex">
          <GitPullRequest className="size-[19px]" aria-hidden="true" />
        </span>
        <div className="min-w-[13rem] flex-1">
          <a href={pr.url || '#'} onClick={(e) => pr.url && openLink(e, pr.url)} className="text-[15px] font-semibold text-fg">
            <span className="font-medium text-faint">#{pr.number}</span> {pr.title}
          </a>
          <div className="mt-px flex flex-wrap gap-x-3 text-xs leading-[18px] text-muted">
            <span className="inline-flex min-w-0 max-w-full items-center gap-1"><GitBranch className="size-3 shrink-0" aria-hidden="true" /><span className="truncate">{pr.branch}</span></span>
            <span className="inline-flex min-w-0 max-w-full items-center gap-1"><HostLogo host={pr.host === 'github' ? 'github' : 'bitbucket'} className="size-3 shrink-0" /><span className="truncate">{pr.host === 'github' ? 'GitHub' : 'Bitbucket'}, {pr.repo}</span></span>
            {pr.authorName && <span>by {pr.authorName}</span>}
            {pr.fromFork && <span>from a fork</span>}
          </div>
        </div>
        <Badge tone={tone}><GateIcon aria-hidden="true" />{pr.state === 'open' ? gate.label : (pr.state === 'merged' ? 'Merged' : 'Declined')}</Badge>
      </div>

      {pr.state === 'open' && !pr.previewUrl && pr.previewNote && (
        <div className="flex gap-2.5 border-t border-line px-[18px] py-3 text-[13px] leading-5 text-fg-2">
          <StatusMark tone="information" size={16} className="mt-0.5" /><RichText text={pr.previewNote} />
        </div>
      )}

      {pr.state === 'open' && pr.approvalsRequired > 1 && <Approvers pr={pr} me={me} />}
      {pr.approval && (
        <div className="flex items-start gap-2.5 border-t border-line px-[18px] py-3 text-[13px] leading-5 text-fg-2">
          <StatusMark tone={pr.approval.decision === 'approved' ? 'success' : 'danger'} size={16} className="mt-0.5" />
          <span>
            <strong className="font-semibold text-fg">{pr.approval.decision === 'approved' ? 'Approved' : 'Changes requested'}</strong>
            {pr.approval.accountId === me ? ' by you' : pr.approval.accountId === pr.authorAccountId ? ' by its author' : ''} {ago(pr.approval.at)}
            {pr.approval.reason && <>: <RichText text={pr.approval.reason} className="inline [&_p]:inline" /></>}
          </span>
        </div>
      )}

      {pr.state === 'open' && !pr.approval && pr.staleApproval && (
        <div className="flex items-start gap-2.5 border-t border-line px-[18px] py-3 text-[13px] leading-5 text-fg-2">
          <HistoryIcon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden="true" />
          <span>
            <strong className="font-semibold text-fg">Earlier approval no longer counts.</strong>{' '}
            Commit <span className="font-mono text-xs">{pr.staleApproval.commit.slice(0, 7)}</span> was approved{pr.staleApproval.accountId === me ? ' by you' : ''} {ago(pr.staleApproval.at)}; new commits were pushed since, so the current one needs its own approval.
          </span>
        </div>
      )}
      {!mode && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-[18px] py-3">
          <span className="text-[13px] leading-5 text-fg-2">{blockedAsAuthor && canReview ? 'You opened this pull request, so someone else needs to review it.' : gate.text}</span>
          {canReview && !blockedAsAuthor && (
            <span className="flex gap-2">
              {pr.approval?.decision !== 'changes_requested' && <Button size="sm" onClick={() => setMode('changes_requested')}>Request changes</Button>}
              {pr.approval?.decision !== 'approved' && !(pr.approvers || []).some((a) => a.accountId === me) && <Button size="sm" variant="primary" onClick={() => setMode('approved')}><Check aria-hidden="true" />Approve</Button>}
            </span>
          )}
        </div>
      )}
      {mode && (
        <div className="flex flex-col gap-3 border-t border-line px-[18px] py-4">
          <Field label={mode === 'approved' ? 'Note for the record' : 'What needs to change'} error={error}
            hint={mode === 'approved' ? 'Required when this pull request brings in a new failure, or a new serious accessibility issue if your settings ask for a reason.' : undefined}>
            <Textarea rows={2} value={reason} autoFocus onChange={(e) => setReason(e.target.value)}
              placeholder={mode === 'approved' ? 'Why this is fine to merge' : 'For example: search must ignore case'} />
          </Field>
          <div className="flex flex-wrap justify-end gap-2">
            {needsGitHub && (
              <Button className="mr-auto" onClick={async () => {
                try { openLink(null, (await githubSignIn()).url); } catch (e) { setError(e.message); }
              }}>Sign in with GitHub</Button>
            )}
            <Button variant="subtle" onClick={() => { setMode(null); setError(null); setNeedsGitHub(false); }}>Cancel</Button>
            <Button variant={mode === 'approved' ? 'primary' : 'secondary'} loading={busy} onClick={submit}>
              {mode === 'approved' ? `Approve commit ${short}` : 'Request changes'}
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}

// Several approvals per commit: who has approved so far.
function Approvers({ pr, me }) {
  const names = useUserNames(pr.approvers.map((a) => a.accountId));
  const n = pr.approvers.length;
  return (
    <div className="flex items-start gap-2.5 border-t border-line px-[18px] py-3 text-[13px] leading-5 text-fg-2">
      <Users className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden="true" />
      <span>
        <strong className="font-semibold text-fg">{n} of {pr.approvalsRequired} approvals</strong> for commit {pr.commit?.slice(0, 7)}
        {n > 0 && <>: {pr.approvers.map((a) => (a.accountId === me ? 'you' : names[a.accountId] || 'a teammate')).join(', ')}</>}
      </span>
    </div>
  );
}

// ------------------------------------------------------------------ recording

const Recording = React.forwardRef(function Recording({ ev, results, playing, onPlaying, onPick, title, icon: TitleIcon }, ref) {
  const video = useRef(null);
  const [t, setT] = useState(0);
  const [started, setStarted] = useState(false);
  const duration = ev.recordingSeconds || 0;
  const chapters = useMemo(() => results.filter((r) => r.startedAt != null && r.judgedAt != null)
    .sort((a, b) => a.startedAt - b.startedAt), [results]);
  const firstProblem = chapters.find(isProblem);
  const onScreen = chapters.find((c) => t >= c.startedAt && t <= c.judgedAt + 0.5);

  const figure = useRef(null);
  React.useImperativeHandle(ref, () => ({
    seek: (s) => {
      if (!video.current) return;
      video.current.currentTime = s;
      video.current.play().catch(() => {});
    },
    reveal: () => figure.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }),
  }));

  // N and P move between criteria while the recording is in view.
  useEffect(() => {
    const onKey = (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName) || e.target.isContentEditable || !chapters.length) return;
      const idx = chapters.findIndex((c) => t >= c.startedAt && t < c.judgedAt + 0.5);
      if (e.key === 'n') onPick(chapters[Math.min(chapters.length - 1, idx + 1)]);
      if (e.key === 'p') onPick(chapters[Math.max(0, idx - 1)]);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const tick = () => {
    const v = video.current;
    setT(v.currentTime);
    const c = chapters.find((r) => v.currentTime >= r.startedAt && v.currentTime <= r.judgedAt + 0.5);
    onPlaying(c && !v.paused ? c.position : null);
  };

  return (
    <Card as="figure" className="m-0 overflow-hidden">
      {title && <div className="flex items-center gap-2 border-b border-line px-4 py-2 text-[13px] font-semibold">{TitleIcon && <TitleIcon className="size-3.5 text-fg-2" />}{title}</div>}
      <div ref={figure} className="relative bg-video">
        <video ref={video} src={ev.recordingUrl} controls preload="metadata" playsInline className="block aspect-[16/10] w-full bg-video object-contain"
          onTimeUpdate={tick} onPlay={() => { setStarted(true); tick(); }} onPause={() => onPlaying(null)}
          onLoadedMetadata={() => { if (firstProblem && video.current) { video.current.currentTime = firstProblem.startedAt; setT(firstProblem.startedAt); } }} />
        {firstProblem && !started && (
          <span className="pointer-events-none absolute left-3 top-3 inline-flex h-[26px] items-center rounded-lg bg-[#1e1f21]/90 px-2.5 text-xs font-medium text-white">
            Starts at the {firstProblem.status === 'failed' ? 'failure' : 'problem'}, {clock(firstProblem.startedAt)}
          </span>
        )}
      </div>
      {duration > 0 && chapters.length > 0 && (
        <figcaption className="flex flex-col gap-3 px-4 pb-4 pt-3.5">
          <div className="relative h-1.5 rounded-full bg-line" aria-hidden="true">
            {chapters.map((c) => (
              <span key={c.position} className="absolute inset-y-0 rounded-full"
                style={{ left: `${(100 * c.startedAt) / duration}%`, width: `${Math.max(0.8, (100 * (c.judgedAt - c.startedAt)) / duration)}%`, background: TONE_FILL[STATUS[c.status]?.tone] }} />
            ))}
            <span className="absolute -top-[5px] h-4 w-1 -translate-x-1/2 rounded-sm bg-fg transition-[left] duration-200" style={{ left: `${Math.min(100, (100 * t) / duration)}%` }} />
          </div>
          <div className="grid gap-2 @md:grid-cols-2 @2xl:grid-cols-3" aria-label="Chapters">
            {chapters.map((c) => {
              const on = onScreen?.position === c.position;
              return (
                <button key={c.position} type="button" onClick={() => onPick(c)} title={c.title || c.criterion}
                  className={cn('flex min-w-0 flex-col gap-px rounded-[10px] border bg-surface px-3 py-2 text-left transition-colors duration-150 hover:bg-muted-bg',
                    on ? 'border-fg outline outline-1 outline-fg' : 'border-line')}>
                  <span className="flex min-w-0 items-center gap-2 text-[13px] font-semibold text-fg">
                    <StatusMark tone={STATUS[c.status]?.tone} size={14} /><span className="truncate">{c.title || c.criterion}</span>
                  </span>
                  <span className="text-xs text-muted">Criterion {c.number ?? c.position} at {clock(c.startedAt)}</span>
                </button>
              );
            })}
          </div>
          <p className="m-0 flex items-center gap-1.5 text-xs text-muted">Press <Kbd>N</Kbd> and <Kbd>P</Kbd> to move between criteria.</p>
        </figcaption>
      )}
    </Card>
  );
});

// ------------------------------------------------------------------ criteria

// Whether a pull request's failures also happen on the branch it merges into.
function MainCheck({ check, results }) {
  if (!check) return null;
  const failed = results.filter((r) => r.status === 'failed');
  const branch = check.branch || 'the target branch';
  const one = failed.length === 1;
  if (check.state === 'skipped') return <Message tone="information" title={`Not checked on ${branch}`}>{check.note || ''}</Message>;
  if (!failed.length) return null;
  if (check.state === 'queued' || check.state === 'running') {
    return (
      <Message tone="information" title={`Checking ${one ? 'the failure' : 'the failures'} on ${branch}`}>
        {`TestNinja is trying ${one ? 'the failed criterion' : `the ${failed.length} failed criteria`} on ${branch} to see whether this pull request caused ${one ? 'it' : 'them'}.`}
      </Message>
    );
  }
  const old = failed.filter((r) => r.mainStatus === 'failed').length;
  // "absent": the branch does not have the feature yet, so the pull request is what adds it.
  const absent = failed.filter((r) => r.mainStatus === 'absent').length;
  const caused = failed.filter((r) => r.mainStatus === 'passed').length + absent;
  const fresh = failed.length - old;
  if (!old && caused === failed.length) {
    return (
      <Message tone="warning" title="New in this pull request">
        {absent === failed.length
          ? `${one ? 'This feature is' : 'These features are'} not on ${branch} yet, so this pull request caused ${one ? 'the failure' : 'the failures'}.`
          : `${one ? 'The failure does' : `The ${failed.length} failures do`} not happen on ${branch}, so this pull request caused ${one ? 'it' : 'them'}.`}
      </Message>
    );
  }
  if (!old) {
    return (
      <Message tone="information" title={`Could not confirm on ${branch}`}>
        {`TestNinja could not tell whether ${one ? 'this failure happens' : 'these failures happen'} on ${branch} as well, so ${one ? 'it counts' : 'they count'} as new.`}
      </Message>
    );
  }
  const title = `${old === failed.length ? (old === 1 ? 'The failure' : 'All failures') : `${old} of ${failed.length} failures`} also ${old === 1 ? 'happens' : 'happen'} on ${branch}`;
  const them = old === 1 ? 'it' : 'them';
  const rest = fresh > 0 ? ` ${fresh === 1 ? 'One failure is' : `${fresh} failures are`} new and still ${fresh === 1 ? 'needs' : 'need'} a reason to approve.` : '';
  return <Message tone="information" title={title}>{`This pull request did not cause ${them}, so approving needs no reason for ${them}.${rest}`}</Message>;
}

function Criterion({ r, live, current, highlighted, onJump, refFn, branch, showScreen, run, isLatest, codingAgent, site, me, onChanged, runId, analysisPending, onSeek, assignee }) {
  const s = STATUS[r.status] || STATUS.pending;
  const problem = isProblem(r);
  const pending = r.status === 'pending';
  const [expanded, setExpanded] = useState(problem);
  useEffect(() => { if (problem) setExpanded(true); }, [problem]);
  const testing = live && current && pending;
  const byHandWaiting = r.byPerson && r.status === 'could_not_verify';
  const label = pending ? (testing ? 'Testing now' : live ? 'Up next' : 'Waiting')
    : byHandWaiting ? `Criterion ${r.number ?? r.position}: waiting for a person to check it`
      : problem ? `Criterion ${r.number ?? r.position} ${r.status === 'failed' ? 'failed' : 'could not be verified'}` : `Criterion ${r.number ?? r.position}`;
  const tone = pending ? (testing ? 'information' : 'neutral') : s.tone;
  const canOpen = !pending && !live;

  return (
    <li ref={refFn} className={cn('overflow-hidden rounded-[14px] border bg-surface transition-[border-color] duration-200',
      highlighted ? 'border-fg' : 'border-line', pending && !testing && 'opacity-70')}>
      <button type="button" onClick={() => canOpen && setExpanded(!expanded)} aria-expanded={canOpen ? expanded : undefined}
        className={cn('grid w-full grid-cols-[auto_minmax(0,1fr)] items-start gap-x-3 gap-y-1.5 border-0 bg-transparent px-4 py-[13px] text-left @md:grid-cols-[auto_minmax(0,1fr)_auto]', canOpen ? 'cursor-pointer' : 'cursor-default')}>
        {testing
          ? <span className="mt-px flex size-[26px] shrink-0 items-center justify-center rounded-full border-2 border-info border-t-transparent motion-safe:animate-spin" aria-hidden="true" />
          : <StatusMark tone={pending ? 'empty' : tone} size={26} className="mt-px" label={s.label} />}
        <span className="min-w-0 flex-1">
          <span className={cn('block text-xs font-semibold leading-[18px]', problem ? TONE_TEXT[tone] : testing ? 'text-info-text' : 'text-muted')}>{label}</span>
          <RichText text={r.title || r.criterion} className={cn('text-fg', problem && 'font-semibold')} />
        </span>
        {/* Tags sit under the text on a narrow panel, so the criterion keeps its width. */}
        <span className="col-start-2 flex flex-wrap items-center gap-1.5 empty:hidden @md:col-start-3 @md:row-start-1 @md:flex-nowrap @md:pt-0.5">
          {showScreen && r.screen && <ScreenTag screen={r.screen} />}
          {r.where && <PlaceTag place={r.where} />}
          {r.status === 'failed' && (r.mainStatus === 'passed' || r.mainStatus === 'absent') && <Badge tone="warning" size="sm">New in this pull request</Badge>}
          {r.status === 'failed' && r.mainStatus === 'failed' && <Badge tone="outline" size="sm">Also on {branch || 'target'}</Badge>}
          {r.status === 'overridden' && <Badge tone="discovery" size="sm">Accepted</Badge>}
          {r.standing && <Badge tone="outline" size="sm" title="Checked on every run in this project"><Pin aria-hidden="true" />Standing check</Badge>}
          {r.testId && r.group && <Badge tone="outline" size="sm" title="A test from the team's suite"><Layers aria-hidden="true" />{r.group}</Badge>}
          {r.disputed && <Badge tone="warning" size="sm">Disputed</Badge>}
          {r.byPerson && <Badge tone="outline" size="sm" title="A person checks this by hand"><Hand aria-hidden="true" />By hand</Badge>}
          {r.status === 'not_tested' && <Badge tone="neutral" size="sm">Not tested</Badge>}
          {!problem && r.startedAt != null && <span className="font-mono text-xs text-muted">{clock(r.startedAt)}</span>}
        </span>
      </button>
      {expanded && canOpen && (
        <div className="flex flex-col gap-3.5 px-4 pb-4 @md:pl-[54px]">
          {r.byPerson ? (
            <PersonCheck r={r} runId={runId} assignee={assignee} me={me} isLatest={isLatest && Boolean(run)} onChanged={onChanged} />
          ) : (
            <div className="grid gap-2.5 @lg:grid-cols-2">
              {r.expected && <Finding icon={<Target />} label="Expected" text={r.expected} />}
              <Finding icon={<Eye />} label={r.status === 'could_not_verify' ? 'What blocked it' : 'What happened'} tone={problem ? tone : undefined}
                text={r.status === 'could_not_verify' ? (r.observed || r.blocker) : r.observed} />
            </div>
          )}
          {r.overrideReason && <Finding icon={<Check />} label="Accepted because" text={r.overrideReason} />}
          {problem && !r.byPerson && <Analysis r={r} runId={runId} pending={analysisPending} canAct={Boolean(run)} onSeek={onSeek} />}
          {r.plannedSteps?.length > 0 && !r.steps?.length && (
            <Finding icon={<Footprints />} label="The test’s steps" text={r.plannedSteps.map((x, i) => `${i + 1}. ${x}`).join('\n')} />
          )}
          <ApiEvidence api={r.api} />
          {r.steps?.length > 0 && (
            <div className="rounded-[10px] border border-line px-3.5 py-3">
              <div className="mb-1.5 flex items-center gap-1.5 text-xs font-bold leading-4 text-fg-2 [&_svg]:size-3.5"><Footprints />Steps the tester took</div>
              <ol className="m-0 flex flex-col gap-0.5 pl-5 text-[13px] leading-5">
                {r.steps.map((step, i) => <li key={i}><RichText text={step} className="inline [&_p]:inline" /></li>)}
              </ol>
            </div>
          )}
          {(r.screenshotUrl || onJump || r.attempts > 1) && (
            <div className="flex flex-wrap items-center gap-3.5">
              {r.screenshotUrl && (
                <a href={r.screenshotUrl} onClick={(e) => openLink(e, r.screenshotUrl)} title="Open full size"
                  className="block h-[105px] w-[168px] shrink-0 overflow-hidden rounded-[10px] border border-line bg-muted-bg transition-opacity hover:opacity-90">
                  <img src={r.screenshotUrl} alt={`The page when criterion ${r.position} was judged`} loading="lazy" className="block size-full object-cover object-top" />
                </a>
              )}
              <div className="flex flex-col items-start gap-2">
                {onJump && <Button size="sm" onClick={onJump}><Play className="fill-current" aria-hidden="true" />Watch from {clock(r.startedAt)}</Button>}
                {r.attempts > 1 && <span className="text-xs text-muted">Checked {plural(r.attempts, 'time')} before reporting, same result each time.</span>}
              </div>
            </div>
          )}
          <CriterionNotes r={r} me={me} />
          {run && <CriterionActions r={r} run={run} isLatest={isLatest} codingAgent={codingAgent} site={site} onChanged={onChanged} />}
        </div>
      )}
    </li>
  );
}

function Finding({ icon, label, text, tone }) {
  if (!text) return null;
  return (
    <div className={cn('rounded-[10px] border px-3.5 py-3', tone === 'danger' ? 'border-danger-line' : 'border-line')}>
      <div className={cn('mb-1.5 flex items-center gap-1.5 text-xs font-bold leading-4 [&_svg]:size-3.5', tone ? TONE_TEXT[tone] : 'text-fg-2')}>{icon}{label}</div>
      <RichText text={text} className="text-[13px] leading-5 text-fg" />
    </div>
  );
}

// ------------------------------------------------------------------ evidence and history

// One bar per check; a run with many checks (a suite run) gets a fixed-width bar split by result.
const BAR_ORDER = ['passed', 'overridden', 'failed', 'could_not_verify', 'not_tested', 'pending'];
function RunBars({ counts }) {
  const total = BAR_ORDER.reduce((n, k) => n + (counts[k] || 0), 0);
  if (total > 10) {
    return (
      <span className="flex h-5 w-[64px] shrink-0 items-end gap-[3px] @md:w-[87px]" aria-hidden="true">
        {BAR_ORDER.filter((k) => counts[k]).map((k) => (
          <i key={k} className="h-5 min-w-1.5 rounded-[3px]" style={{ flexGrow: counts[k], background: TONE_FILL[STATUS[k].tone] }} />
        ))}
      </span>
    );
  }
  return (
    // A fixed width (ten bars), so the verdicts beside it line up from row to row.
    <span className="flex h-5 shrink-0 items-end gap-[3px] @md:w-[87px]" aria-hidden="true">
      {BAR_ORDER.flatMap((k) => Array.from({ length: counts[k] || 0 }, (_, i) => <i key={`${k}${i}`} className="h-5 w-1.5 rounded-[3px]" style={{ background: TONE_FILL[STATUS[k].tone] }} />))}
    </span>
  );
}

function History({ runs, current, onOpen }) {
  return (
    <section className="flex flex-col gap-3">
      <SectionTitle title="History">{runs.length} runs on this work item</SectionTitle>
      <ul className="m-0 list-none divide-y divide-line overflow-hidden rounded-[14px] border border-line p-0">
        {runs.map((r) => {
          const v = verdictOf(r);
          const counts = r.counts || {};
          const on = r.id === current;
          return (
            <li key={r.id}>
              <button type="button" onClick={() => onOpen(r.id)} aria-current={on ? 'true' : undefined}
                className="flex w-full flex-wrap items-center gap-x-3.5 gap-y-1 border-0 bg-transparent px-4 py-3 text-left transition-colors duration-150 hover:bg-muted-bg @md:flex-nowrap">
                <RunBars counts={counts} />
                <span className={cn('shrink-0 font-bold @md:w-[104px]', TONE_TEXT[v.tone])}>{v.label}</span>
                {/* On a narrow panel the summary takes its own line instead of shrinking to a few letters. */}
                <span className="order-last basis-full truncate text-[13px] text-fg-2 @md:order-none @md:min-w-0 @md:flex-1 @md:basis-auto @md:text-sm">{r.commit ? `Commit ${r.commit.slice(0, 7)}, ` : ''}{r.statusLine}{r.outdated ? ' (outdated)' : ''}</span>
                {on && <Badge tone="outline" size="sm" className="ml-auto @md:ml-0">Showing</Badge>}
                <span className={cn('shrink-0 text-right text-[13px] text-muted @md:w-[76px]', !on && 'ml-auto @md:ml-0')}>{ago(r.createdAt)}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function Loading() {
  return (
    <Card className="flex flex-col gap-5 p-5" aria-label="Loading TestNinja">
      <div className="flex items-center gap-2.5"><Skeleton className="size-7 rounded-lg" /><Skeleton className="h-3.5 w-40" /></div>
      <div className="flex items-center gap-5">
        <Skeleton className="size-[104px] rounded-full" />
        <div className="flex flex-1 flex-col gap-2.5"><Skeleton className="h-7 w-44" /><Skeleton className="h-3.5 w-4/5" /><Skeleton className="h-3.5 w-3/5" /></div>
      </div>
    </Card>
  );
}

function ScreenTag({ screen }) {
  const s = screenInfo(screen);
  return (
    <Badge tone="outline" size="sm" title={s.app ? `Checked in the app on ${s.label}` : `Checked on a ${s.label.toLowerCase()} screen (${s.title})`}>
      <s.Icon aria-hidden="true" />{s.label}
    </Badge>
  );
}
