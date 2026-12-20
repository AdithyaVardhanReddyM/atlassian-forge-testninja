// The app map on the TestNinja page in Jira (backend appmap.py and coverage.py).
//
// Every screen of the app with its picture, the moves people make between screens (thicker when
// made more often), and on each screen what the tests cover, the problems explorers found, its
// design and how it compares across platforms. Two layouts:
//   Flow    screens laid out by how far they are from the start screen, joined by the moves
//           testers and explorers made (left to right), the way a person goes through the app
//   Areas   the coverage tree: the app, its areas (the first part of the address), its screens
//
// "Explore the app" sends explorer agents in (Explore.jsx): the map fills in while they work,
// each one can be watched live, and what they find lands on the screens. A screen opens over the
// canvas (ScreenView.jsx) with its pictures, ways in and out, problems, platforms and design.
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle, AppWindow, BookOpen, CircleDashed, Compass, ExternalLink, Eye, Layers, Loader2, Map as MapIcon, Maximize2, Minus, Network, Plus, Waypoints, X,
} from 'lucide-react';
import { getCoverage, getExploration, listExplorations, listProblems, publishCoverage } from '../api.js';
import { Button } from '@/components/ui/button';
import { Card, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { AndroidLogo, AppleLogo, FigmaLogo, HostLogo } from '@/components/brands';
import { Beam, Message, Skeleton } from '@/components/kit';
import { ago, cn, openLink, plural } from '@/lib/utils';
import LiveRun from '../panel/LiveRun.jsx';
import { Canvas as AreaCanvas, Delta, Inspector, RULES, screenName, Tile, toneOf } from './Coverage.jsx';
import { ExplorationStatus, ExploreForm } from './Explore.jsx';
import ScreenView from './ScreenView.jsx';

const BAR = { danger: 'var(--tn-danger)', warning: 'var(--tn-warning)', success: 'var(--tn-success)', none: 'var(--tn-border-strong)' };
const TEXT = { danger: 'text-danger-text', warning: 'text-warning-text', success: 'text-success-text', none: 'text-muted' };

export default function AppMap({ project, site, onOpenSuite, filter }) {
  const [days, setDays] = useState('30');
  const [app, setApp] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [selected, setSelected] = useState({ kind: 'app' });
  const [tab, setTab] = useState('overview');
  const [picked, setPicked] = useState(() => new Set());
  const [published, setPublished] = useState(null);
  const [publishing, setPublishing] = useState(false);
  const [layout, setLayout] = useState('flow');
  const [side, setSide] = useState('inspector');          // inspector, explore, status
  const [exploration, setExploration] = useState(null);
  const [watching, setWatching] = useState(null);
  const [problems, setProblems] = useState([]);
  const [open, setOpen] = useState(null);                 // the screen shown over the canvas

  const load = useCallback((quiet) => {
    if (!quiet) setError(null);
    return getCoverage(app, Number(days), project).then((d) => { setData(d); if (d.app && d.app !== app) setApp(d.app); return d; })
      .catch((e) => { if (!quiet) setError(e.message); });
  }, [app, days, project]);
  useEffect(() => { setData(null); load(); }, [load]);
  useEffect(() => { setSelected({ kind: 'app' }); setPicked(new Set()); setPublished(null); setOpen(null); }, [app, project]);
  const loadProblems = useCallback(() => {
    if (!data?.app) return;
    listProblems(data.app).then((r) => setProblems(r.problems || [])).catch(() => {});
  }, [data?.app]);
  useEffect(() => { loadProblems(); }, [loadProblems]);
  // The latest exploration of this app, and while one runs, the map and the explorers every few
  // seconds.
  useEffect(() => {
    if (!data?.app) return;
    listExplorations(data.app).then((r) => {
      const latest = r.running || (r.explorations || [])[0] || null;
      setExploration(latest);
    }).catch(() => {});
  }, [data?.app]);
  const running = exploration?.state === 'running';
  useEffect(() => {
    if (!running) return undefined;
    let live = true;
    let n = 0;
    const tick = async () => {
      n += 1;
      try {
        const r = await getExploration(exploration.id);
        if (!live) return;
        setExploration(r.exploration);
        if (r.exploration.state !== 'running') { load(true); loadProblems(); return; }
        if (n % 2 === 0) { load(true); loadProblems(); }
      } catch { /* the next tick tries again */ }
      if (live) setTimeout(tick, 4000);
    };
    const t = setTimeout(tick, 2500);
    return () => { live = false; clearTimeout(t); };
  }, [running, exploration?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const byPath = useMemo(() => Object.fromEntries((data?.screens || []).map((s) => [s.path, s])), [data]);
  const publish = async () => {
    setPublishing(true);
    try { setPublished(await publishCoverage(data.app, Number(days), project)); setError(null); } catch (e) { setError(e.message); } finally { setPublishing(false); }
  };
  const launched = (e) => { setExploration(e); setSide('status'); setWatching(null); load(true); };
  const cover = (path) => {
    const ids = (data?.gaps || []).filter((g) => g.path === path).map((g) => g.id);
    setOpen(null);
    setSelected({ kind: 'screen', path });
    setSide('inspector');
    if (ids.length) { setPicked((p) => new Set([...p, ...ids])); setTab('gaps'); }
  };

  if (error && !data) return <div className="flex flex-col gap-4">{filter && <div>{filter}</div>}<Message tone="danger" title="The app map could not load">{error}</Message></div>;
  if (!data) {
    return (
      <div className="flex flex-col gap-4">
        <div className="flex items-center gap-3">{filter}<Skeleton className="h-9 w-56" /></div>
        <div className="grid grid-cols-2 gap-4 @4xl:grid-cols-4"><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /></div>
        <div className="grid gap-4 @4xl:grid-cols-[minmax(0,1fr)_340px]"><Skeleton className="h-[480px]" /><Skeleton className="h-[480px]" /></div>
      </div>
    );
  }
  if (!data.app) return <div className="flex flex-col gap-4">{filter && <div>{filter}</div>}<EmptyMap onLaunched={(e) => { setExploration(e); load(true); }} /></div>;

  const s = data.summary;
  const problemCount = (s.problems?.high || 0) + (s.problems?.medium || 0) + (s.problems?.low || 0);
  const appOptions = data.apps.map((a) => ({ value: a.id, label: a.label, hint: plural(a.screens, 'screen'), icon: a.host === 'web' ? <AppWindow className="size-4 text-muted" aria-hidden="true" /> : <HostLogo host={a.host} className="size-4" /> }));
  const select = (sel) => { setSelected(sel); setSide('inspector'); if (tab === 'tests' && sel.kind === 'screen' && byPath[sel.path]?.state === 'unvisited') setTab('overview'); };
  const openScreen = (path) => { setSelected({ kind: 'screen', path }); setOpen(path); };
  const wide = side !== 'inspector';

  return (
    <section className="flex flex-col gap-4" aria-label="App map">
      {/* Filters wrap among themselves; the two actions keep their place on the first line. */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
          {filter}
          {data.apps.length > 1 ? (
            <Select value={data.app} onValueChange={setApp} options={appOptions} aria-label="App" className="w-60" />
          ) : (
            <span className="flex h-9 items-center gap-2 rounded-[10px] border border-line px-3 text-sm font-semibold text-fg" title="The app this map is for">
              {appOptions[0].icon}{data.appInfo.label}
              {data.appInfo.repo && <span className="font-normal text-muted">{data.appInfo.repo}</span>}
            </span>
          )}
          <Segmented label="Period" value={days} onChange={setDays}
            options={[{ value: '7', label: '7 days' }, { value: '30', label: '30 days' }, { value: '90', label: '90 days' }]} />
          <Segmented label="Layout" value={layout} onChange={setLayout}
            options={[{ value: 'flow', label: 'Flow', icon: <Network aria-hidden="true" /> }, { value: 'areas', label: 'Areas', icon: <Layers aria-hidden="true" /> }]} />
        </div>
        <span className="flex shrink-0 items-center gap-2">
          {published && <Button variant="link" size="sm" onClick={(e) => openLink(e, published.url)}>Open the page<ExternalLink aria-hidden="true" /></Button>}
          <Button loading={publishing} onClick={publish} title="Write the app map to a Confluence page that TestNinja keeps current">
            {!publishing && <BookOpen aria-hidden="true" />}{published || data.published ? 'Update in Confluence' : 'Publish to Confluence'}
          </Button>
          {running
            ? <Button onClick={() => setSide('status')}><Loader2 className="animate-spin" aria-hidden="true" />Exploring</Button>
            : <Button variant="primary" onClick={() => setSide('explore')}><Compass aria-hidden="true" />Explore the app</Button>}
        </span>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      {exploration && <ExplorationBar e={exploration} watching={watching} onWatch={setWatching} onDetails={() => setSide('status')} onExplore={() => setSide('explore')} />}
      {watching && (
        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <span className="text-[13px] font-semibold text-fg">Explorer {exploration?.explorers.find((x) => x.runId === watching)?.explorer}, live</span>
            <Button variant="subtle" size="sm" onClick={() => setWatching(null)}><X aria-hidden="true" />Close</Button>
          </div>
          <LiveRun key={watching} run={{ id: watching, results: [] }} />
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 @4xl:grid-cols-4">
        <Tile icon={<MapIcon />} label="Screens on the map" value={data.screens.length}
          foot={<span className="text-xs text-muted">{s.explored ? `${s.explored} explored, ` : ''}{s.reached} reached by tests</span>} />
        <Tile icon={<Waypoints />} label="Interactions tested" info={RULES}
          value={s.pct == null ? '–' : <><span className="mr-1 text-[15px] font-semibold text-muted">up to</span>{s.pct}%</>}
          foot={<Delta value={s.pct} previous={s.previous} period={data.period.days} />} />
        <Tile icon={<AlertTriangle />} label="Open problems" value={problemCount}
          foot={<span className="text-xs text-fg-2">{s.problems?.high ? <><strong className="font-semibold text-danger-text">{s.problems.high}</strong> high</> : problemCount ? 'None high' : 'Explore to find them'}</span>} />
        <Tile icon={<CircleDashed />} label="Gaps" value={s.gaps}
          foot={<span className="text-xs text-fg-2">{s.high ? <><strong className="font-semibold text-danger-text">{s.high}</strong> to cover first</> : 'None stand out'}</span>} />
      </div>

      {/* A screen opens over the map and its panel, so its pictures and tabs have the room. */}
      {/* The side panel takes the canvas's height exactly (it scrolls inside), so the two
          cards always end on the same line. */}
      <div className={cn('relative grid gap-4', open && 'min-h-[700px]', wide ? '@4xl:grid-cols-[minmax(0,1fr)_400px] @6xl:grid-cols-[minmax(0,1fr)_440px]' : '@4xl:grid-cols-[minmax(0,1fr)_360px]')}>
        {open && (
          <ScreenView app={data.app} path={open} mapScreen={byPath[open]} site={site} project={project}
            onClose={() => setOpen(null)} onSelect={openScreen} onCover={cover}
            onProblemsChanged={() => { loadProblems(); load(true); }} />
        )}
        <div className="relative min-w-0">
          {layout === 'flow'
            ? <FlowCanvas data={data} selected={selected} onSelect={select} onOpen={openScreen} />
            : <AreaCanvas data={data} selected={selected} onSelect={select} />}
        </div>
        <div className="relative min-w-0">
        <Card className="flex h-[560px] min-w-0 flex-col overflow-hidden p-0 @4xl:absolute @4xl:inset-0 @4xl:h-auto">
          {side === 'explore' && <ExploreForm app={data.app} appLabel={data.appInfo.label} last={exploration?.state !== 'running' ? exploration : null}
            onCancel={() => setSide('inspector')} onLaunched={launched} />}
          {side === 'status' && exploration && (
            <ExplorationStatus exploration={exploration} watching={watching} onWatch={setWatching}
              onClose={() => setSide('inspector')} onStopped={(e) => { setExploration(e); load(true); }} />
          )}
          {(side === 'inspector' || (side === 'status' && !exploration)) && (
            <Inspector data={data} byPath={byPath} selected={selected} onSelect={select} tab={tab} setTab={setTab}
              picked={picked} setPicked={setPicked} project={project} site={site} onOpenSuite={onOpenSuite} days={Number(days)}
              problems={problems} onOpenScreen={openScreen} onProblemsChanged={() => { loadProblems(); load(true); }} bare />
          )}
        </Card>
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- the exploration strip

function ExplorationBar({ e, watching, onWatch, onDetails, onExplore }) {
  const running = e.state === 'running';
  const s = e.summary || {};
  const fresh = running || (e.finishedAt && Date.now() - new Date(e.finishedAt) < 3 * 24 * 3600 * 1000);
  if (!fresh) return null;
  const body = (
    <Card className="flex flex-col p-0">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2.5 px-4 py-3">
        <span className="flex min-w-0 items-center gap-3">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-[10px] border border-line text-accent-text">
            <Compass className="size-[18px]" aria-hidden="true" />
          </span>
          <span className="min-w-0">
            <span className="block text-[14px] font-semibold text-fg">
              {running ? `Exploring ${e.appLabel}` : e.state === 'cancelled' ? 'Last exploration was stopped' : 'Last exploration'}
            </span>
            <span className="block text-xs text-muted">
              {plural(e.explorers.length, 'explorer')}, {running ? `started ${ago(e.createdAt)}, up to ${e.minutes} minutes` : `finished ${ago(e.finishedAt)}`}
              {e.trigger === 'pull_request' ? ', around a pull request' : ''}
            </span>
          </span>
        </span>
        <span className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
          <span><strong className="font-semibold tabular-nums text-fg">{s.screens ?? 0}</strong> <span className="text-muted">{(s.screens ?? 0) === 1 ? 'screen' : 'screens'}</span></span>
          <span><strong className="font-semibold tabular-nums text-fg">{s.newScreens?.length ?? 0}</strong> <span className="text-muted">new</span></span>
          <span><strong className={cn('font-semibold tabular-nums', s.problems ? 'text-danger-text' : 'text-fg')}>{s.problems ?? 0}</strong> <span className="text-muted">{s.problems === 1 ? 'problem' : 'problems'}</span></span>
        </span>
        <span className="ml-auto flex gap-2">
          {!running && <Button size="sm" onClick={onExplore}><Compass aria-hidden="true" />Explore again</Button>}
          <Button size="sm" variant={running ? 'secondary' : 'subtle'} onClick={onDetails}>{running ? 'Explorers' : 'Details'}</Button>
        </span>
      </div>
      {/* While it runs, each explorer and what it is doing, in even columns; one opens its live view. */}
      {running && (
        <div className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-2 border-0 border-t border-solid border-line px-4 py-2.5">
          {e.explorers.map((x) => (
            <button key={x.runId} type="button" onClick={() => x.live && onWatch(watching === x.runId ? null : x.runId)} disabled={!x.live}
              title={x.lastStep || x.stateLabel} aria-pressed={watching === x.runId}
              className={cn('flex h-8 min-w-0 items-center gap-2 rounded-[10px] border px-2.5 text-left text-xs disabled:cursor-default',
                watching === x.runId ? 'border-accent text-fg' : 'border-line text-fg-2 enabled:hover:border-line-strong')}>
              <span className={cn('flex size-[18px] shrink-0 items-center justify-center rounded-full text-[10.5px] font-bold text-white', x.state === 'running' || x.state === 'queued' ? 'bg-accent' : x.state === 'finished' ? 'bg-success' : 'bg-faint')}>{x.explorer}</span>
              <span className="min-w-0 flex-1 truncate">{x.state === 'queued' ? 'Getting ready' : x.lastStep || x.stateLabel}</span>
              {x.live && <span className="inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-muted"><Eye className="size-3" aria-hidden="true" />{watching === x.runId ? 'Watching' : 'Watch'}</span>}
            </button>
          ))}
        </div>
      )}
    </Card>
  );
  return running ? <Beam on className="rounded-2xl">{body}</Beam> : body;
}

// ---------------------------------------------------------------- empty

function EmptyMap({ onLaunched }) {
  const [exploring, setExploring] = useState(false);
  return (
    <div className="grid items-start gap-4 @4xl:grid-cols-[minmax(0,1fr)_420px]">
      <Card className="flex flex-col items-center gap-3 px-6 py-14 text-center">
        <MapIcon className="size-8 text-muted" aria-hidden="true" />
        <h2 className="m-0 text-[17px] font-semibold">No app map yet</h2>
        <p className="m-0 max-w-[520px] text-[13px] leading-5 text-muted">
          Send explorer agents into your app: they map every screen with a picture, how the screens connect, and the problems a user would run into. Test runs fill in the map too, with what your tests cover.
        </p>
        {!exploring && <Button variant="primary" onClick={() => setExploring(true)}><Compass aria-hidden="true" />Explore the app</Button>}
      </Card>
      {exploring && (
        <Card className="flex h-[640px] min-w-0 flex-col overflow-hidden p-0">
          <ExploreForm app={null} onCancel={() => setExploring(false)} onLaunched={(e) => { setExploring(false); onLaunched(e); }} />
        </Card>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- the flow layout

const CARD_W = 232;
const PHONE_W = 150;
const FOOT = 80;
const COL_GAP = 120;
const ROW_GAP = 30;
const LOOSE_GAP = 72;
const ZOOM_STEPS = [0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5];

export function sizeOf(s) {
  const c = s.capture;
  const tall = (c && c.width && c.height / c.width > 1.4) || (!c && s.platform === 'mobile');
  if (tall) {
    const img = c ? Math.round(PHONE_W * Math.min(2.2, c.height / c.width)) : Math.round(PHONE_W * 1.9);
    return { w: PHONE_W, img, h: img + FOOT, tall: true };
  }
  if (c?.url) {
    const img = Math.round(CARD_W * Math.min(0.7, Math.max(0.45, (c.height || 900) / (c.width || 1440))));
    return { w: CARD_W, img, h: img + FOOT, tall: false };
  }
  return { w: CARD_W, img: 0, h: 86, tall: false };
}

// Pages of one kind ("/classes/20261223-04", "/classes/20261221-05", …) are one card on the map:
// the same screen with other data. A last part with a digit in it (an id, a date, a number) marks
// them; three or more under one address make a group.
const ID_PART = /\d/;
const singular = (w) => (/ies$/.test(w) ? w.replace(/ies$/, 'y') : /(ss|x|ch|sh)es$/.test(w) ? w.replace(/es$/, '') : /(ss|us)$/.test(w) ? w : w.replace(/s$/, ''));
function groupKey(path) {
  const parts = path.split('/');
  if (parts.length < 3) return null;
  const key = parts.map((x, i) => (i > 1 && x && (ID_PART.test(x) || x === ':id') ? ':id' : x)).join('/');
  return key.includes(':id') ? key : null;
}
// "Class pages" for /classes/:id, "Invoice recurring pages" for /invoices/:id/recurring.
function groupTitle(key) {
  const parts = key.split('/').filter(Boolean);
  const at = parts.indexOf(':id');
  const words = [singular((parts[at - 1] || 'item').replace(/[-_]+/g, ' ')), ...parts.slice(at + 1).filter((x) => x !== ':id').map((x) => x.replace(/[-_]+/g, ' '))];
  return `${words.join(' ').replace(/^./, (c) => c.toUpperCase())} pages`;
}
export function groupScreens(screens, moves) {
  const buckets = {};
  for (const s of screens) { const k = groupKey(s.path); if (k) (buckets[k] ||= []).push(s); }
  const into = {};
  const out = [];
  const made = new Set();
  for (const s of screens) {
    const k = groupKey(s.path);
    const members = k && buckets[k];
    if (!members || members.length < 3) { out.push(s); into[s.path] = s.path; continue; }
    into[s.path] = k;
    if (made.has(k)) continue;
    made.add(k);
    const visited = members.filter((m) => m.state !== 'unvisited');
    const rep = [...members].sort((a, b) => (b.state !== 'unvisited') - (a.state !== 'unvisited') || Boolean(b.capture?.url) - Boolean(a.capture?.url) || (b.runs || 0) - (a.runs || 0))[0];
    const pcts = visited.map((m) => m.pct).filter((x) => x != null);
    const sum = (key) => members.reduce((t, m) => {
      for (const [sev, n] of Object.entries(m[key] || {})) t[sev] = (t[sev] || 0) + n;
      return t;
    }, {});
    const parents = members.map((m) => m.parent).filter(Boolean);
    out.push({
      ...rep, path: k, title: groupTitle(k),
      state: visited.length ? 'visited' : 'unvisited', explored: members.some((m) => m.explored),
      pct: pcts.length ? Math.round(pcts.reduce((a, b) => a + b, 0) / pcts.length) : null,
      problems: sum('problems'), platforms: [...new Set(members.flatMap((m) => m.platforms || []))],
      parent: parents.sort((a, b) => parents.filter((x) => x === b).length - parents.filter((x) => x === a).length)[0] || null,
      capture: rep.capture || members.find((m) => m.capture?.url)?.capture || null,
      design: null,
      group: { count: members.length, visited: visited.length, members: members.map((m) => m.path), rep: rep.path },
    });
  }
  const merged = {};
  for (const m of moves || []) {
    const from = into[m.from];
    const to = into[m.to];
    if (!from || !to || from === to) continue;
    const key = `${from}>${to}`;
    const e = (merged[key] ||= { from, to, tests: 0, explores: 0, via: [] });
    e.tests += m.tests || 0;
    e.explores += m.explores || 0;
    e.via = [...e.via, ...(m.via || [])].sort((a, b) => b[1] - a[1]).slice(0, 3);
  }
  return { screens: out, moves: Object.values(merged), into };
}

// Columns by how many moves a screen is from the start screen, ordered so moves cross less, and
// placed level with the screens they are reached from. A move that skips columns runs through the
// gaps between cards. Screens no move or link reaches sit in their own row under the map.
export function layoutFlow(allScreens, allMoves) {
  const { screens, moves, into } = groupScreens(allScreens, allMoves);
  const has = new Set(screens.map((s) => s.path));
  const edges = [];
  const seen = new Set();
  for (const m of moves) {
    if (!has.has(m.from) || !has.has(m.to) || m.from === m.to) continue;
    const k = `${m.from}>${m.to}`;
    if (seen.has(k)) continue;
    seen.add(k);
    edges.push({ from: m.from, to: m.to, count: (m.tests || 0) + (m.explores || 0), tests: m.tests, explores: m.explores, via: m.via || [] });
  }
  for (const s of screens) {
    const parent = s.parent && into[s.parent];
    const k = `${parent}>${s.path}`;
    if (s.state === 'unvisited' && parent && parent !== s.path && has.has(parent) && !seen.has(k) && !edges.some((e) => e.to === s.path)) {
      seen.add(k);
      edges.push({ from: parent, to: s.path, count: 0, link: true, via: [] });
    }
  }
  const out = {};
  const inn = {};
  for (const e of edges) { (out[e.from] ||= []).push(e.to); (inn[e.to] ||= []).push(e.from); }
  const linked = screens.filter((s) => out[s.path] || inn[s.path]);
  const loose = screens.filter((s) => !out[s.path] && !inn[s.path]);
  const paths = linked.map((s) => s.path);
  const depth = {};
  const bfs = (root) => {
    depth[root] = depth[root] ?? 0;
    const q = [root];
    while (q.length) {
      const x = q.shift();
      for (const y of out[x] || []) if (depth[y] == null) { depth[y] = depth[x] + 1; q.push(y); }
    }
  };
  // The start: a screen nothing leads to (a sign-in page) that reaches the most screens; else
  // the home page; else the screen with the most ways out.
  const reach = (root) => {
    const seenR = new Set([root]);
    const q = [root];
    while (q.length) { const x = q.shift(); for (const y of out[x] || []) if (!seenR.has(y)) { seenR.add(y); q.push(y); } }
    return seenR.size;
  };
  const entries = paths.filter((p) => !(inn[p] || []).length && (out[p] || []).length)
    .map((p) => ({ p, n: reach(p) })).sort((a, b) => b.n - a.n || (a.p === '/' ? -1 : b.p === '/' ? 1 : a.p.localeCompare(b.p)));
  const home = has.has('/') && out['/'] ? reach('/') : 0;
  // A sign-in screen that leads into the app is where a person starts, even when a sign-out
  // leads back to it.
  const SIGN_IN = /(^|\/)(sign-?in|log-?in|login|signin)(\/|$)/i;
  const signIn = paths.find((p) => SIGN_IN.test(p) && (out[p] || []).length);
  const start = signIn || (entries.length && entries[0].n >= home ? entries[0].p : null)
    || (home ? '/' : [...paths].sort((a, b) => ((out[b]?.length || 0) - (inn[b]?.length || 0)) - ((out[a]?.length || 0) - (inn[a]?.length || 0)))[0]);
  if (start) bfs(start);
  // Screens nothing leads to from the start: other starting points, beside the first.
  for (let guard = 0; guard < paths.length; guard += 1) {
    const rest = paths.filter((p) => depth[p] == null);
    if (!rest.length) break;
    const next = rest.find((p) => !(inn[p] || []).some((q) => depth[q] == null)) || rest[0];
    const reached = (out[next] || []).filter((q) => depth[q] != null).map((q) => depth[q]);
    depth[next] = reached.length ? Math.max(0, Math.min(...reached) - 1) : 0;
    bfs(next);
  }
  const cols = [];
  for (const s of linked) (cols[depth[s.path]] ||= []).push(s);
  for (let d = 0; d < cols.length; d += 1) cols[d] ||= [];
  for (const c of cols) c.sort((a, b) => (a.state === 'unvisited') - (b.state === 'unvisited') || a.path.localeCompare(b.path));
  const index = {};
  const reindex = () => cols.forEach((c) => c.forEach((s, i) => { index[s.path] = i; }));
  reindex();
  const near = (s, d, list) => (list[s.path] || []).filter((p) => depth[p] === d);
  for (let sweep = 0; sweep < 4; sweep += 1) {
    for (let d = 1; d < cols.length; d += 1) {
      const key = (s) => { const ps = near(s, d - 1, inn); return ps.length ? ps.reduce((a, p) => a + index[p], 0) / ps.length : index[s.path]; };
      cols[d].sort((a, b) => key(a) - key(b));
      reindex();
    }
    for (let d = cols.length - 2; d >= 0; d -= 1) {
      const key = (s) => { const ns = near(s, d + 1, out); return ns.length ? ns.reduce((a, p) => a + index[p], 0) / ns.length : index[s.path]; };
      cols[d].sort((a, b) => key(a) - key(b));
      reindex();
    }
  }

  // Phone apps run top to bottom: a row per step, phones side by side, the way phone flows are
  // drawn. Web apps run left to right: a column per step, cards stacked.
  const down = linked.length > 0 && linked.filter((s) => sizeOf(s).tall).length >= linked.length * 0.6;
  const along = (sz) => (down ? sz.h : sz.w);       // size in the direction of the flow
  const across = (sz) => (down ? sz.w : sz.h);      // size across it
  const STEP = down ? 84 : COL_GAP;
  const SIDE = down ? 28 : ROW_GAP;
  const P = (r, c) => (down ? `${c},${r}` : `${r},${c}`);
  const rank = [];
  let r = 0;
  cols.forEach((c, d) => {
    const size = c.length ? Math.max(...c.map((s) => along(sizeOf(s)))) : CARD_W / 2;
    rank[d] = { start: r, end: r + size, size };
    r += size + STEP;
  });
  const nodes = [];
  const by = {};
  cols.forEach((c, d) => {
    let at = 0;
    for (const s of c) {
      const sz = sizeOf(s);
      const n = { id: s.path, screen: s, ...sz, col: d, r: rank[d].start + (rank[d].size - along(sz)) / 2, c: at, A: along(sz), C: across(sz) };
      nodes.push(n);
      by[n.id] = n;
      at += n.C + SIDE;
    }
  });
  // Across: each card level with the cards it is reached from (and leads to), without overlaps.
  const centre = (n) => n.c + n.C / 2;
  const place = (d, list) => {
    const col = cols[d].map((s) => by[s.path]);
    if (!col.length) return;
    const want = col.map((n) => {
      const ns = near(n.screen, list === inn ? d - 1 : d + 1, list).map((p) => by[p]);
      return ns.length ? ns.reduce((a, m) => a + centre(m), 0) / ns.length - n.C / 2 : n.c;
    });
    let edge = -Infinity;
    col.forEach((n, i) => { n.c = Math.max(want[i], edge + SIDE); edge = n.c + n.C; });
    const drift = col.reduce((a, n, i) => a + (n.c - want[i]), 0) / col.length;
    col.forEach((n) => { n.c -= drift; });
  };
  for (let pass = 0; pass < 3; pass += 1) {
    for (let d = 1; d < cols.length; d += 1) place(d, inn);
    for (let d = cols.length - 2; d >= 0; d -= 1) place(d, out);
  }
  for (let d = 1; d < cols.length; d += 1) place(d, inn);
  const low = Math.min(0, ...nodes.map((n) => n.c));
  nodes.forEach((n) => { n.c -= low; });

  // Ports: several moves leaving (or entering) one card spread along its side.
  const outs = {};
  const ins = {};
  for (const e of edges) { (outs[e.from] ||= []).push(e); (ins[e.to] ||= []).push(e); }
  const port = (list, e, n) => {
    const i = list.indexOf(e);
    const spread = Math.min(12, (n.C - 24) / Math.max(1, list.length));
    return n.c + n.C / 2 + (i - (list.length - 1) / 2) * spread;
  };
  // A line through a step it skips: the middle of the free gap nearest to where the line is.
  const lane = (d, want) => {
    const col = cols[d].map((s) => by[s.path]).sort((a, b) => a.c - b.c);
    const gaps = [col.length ? col[0].c - SIDE / 2 : want];
    for (let i = 1; i < col.length; i += 1) gaps.push((col[i - 1].c + col[i - 1].C + col[i].c) / 2);
    if (col.length) gaps.push(col[col.length - 1].c + col[col.length - 1].C + SIDE / 2);
    return gaps.reduce((best, g) => (Math.abs(g - want) < Math.abs(best - want) ? g : best), gaps[0]);
  };
  const curve = (r1, c1, r2, c2) => { const k = (r2 - r1) * 0.5; return ` C${P(r1 + k, c1)} ${P(r2 - k, c2)} ${P(r2, c2)}`; };
  const links = edges.map((e) => {
    const a = by[e.from];
    const b = by[e.to];
    if (!a || !b) return null;
    if (b.col > a.col) {
      const r1 = a.r + a.A;
      const c1 = port((outs[e.from] || []).filter((f) => by[f.to] && by[f.to].col > a.col).sort((p, q) => by[p.to].c - by[q.to].c), e, a);
      const r2 = b.r;
      const c2 = port((ins[e.to] || []).filter((f) => by[f.from] && by[f.from].col < b.col).sort((p, q) => by[p.from].c - by[q.from].c), e, b);
      let d = `M${P(r1, c1)}`;
      let pr = r1;
      let pc = c1;
      let mid = null;
      for (let k = a.col + 1; k < b.col; k += 1) {
        const t = (rank[k].start - r1) / Math.max(1, r2 - r1);
        const lc = lane(k, c1 + (c2 - c1) * t);
        d += curve(pr, pc, rank[k].start - 10, lc) + ` L${P(rank[k].end + 10, lc)}`;
        if (!mid) mid = [(rank[k].start + rank[k].end) / 2, lc];
        pr = rank[k].end + 10;
        pc = lc;
      }
      d += curve(pr, pc, r2, c2);
      const [mr, mc] = mid || [(pr + r2) / 2, (pc + c2) / 2];
      return { ...e, a, b, d, mid: down ? [mc, mr] : [mr, mc] };
    }
    // Back (or within a step): an arch beside the cards (above them, or left of them going down).
    const r1 = a.r + a.A / 2 + 14;
    const c1 = a.c;
    const r2 = b.r + b.A / 2 - 14;
    const c2 = b.c;
    const arch = Math.min(c1, c2) - 56 - Math.min(80, Math.abs(r2 - r1) * 0.12);
    const d = `M${P(r1, c1)} C${P(r1, arch)} ${P(r2, arch)} ${P(r2, c2)}`;
    const mc = (c1 + 6 * arch + c2) / 8;
    return { ...e, a, b, d, back: true, arch, mid: down ? [mc, (r1 + r2) / 2] : [(r1 + r2) / 2, mc] };
  }).filter(Boolean);
  for (const n of nodes) { n.x = down ? n.c : n.r; n.y = down ? n.r : n.c; }
  let width = Math.max(0, ...nodes.map((n) => n.x + n.w));
  let height = Math.max(0, ...nodes.map((n) => n.y + n.h));

  // Screens nothing leads to or from: a row of their own under the map, in address order.
  const labels = [];
  if (loose.length) {
    const top0 = nodes.length ? height + LOOSE_GAP : 0;
    if (nodes.length) labels.push({ x: 0, y: top0 - 30, text: `Not linked from other screens yet (${loose.length})` });
    const rowW = Math.max(width, 4 * (CARD_W + ROW_GAP));
    let lx = 0;
    let ly = top0;
    let rowH = 0;
    const first = nodes.length;
    for (const s of [...loose].sort((a, b) => (a.state === 'unvisited') - (b.state === 'unvisited') || a.path.localeCompare(b.path))) {
      const sz = sizeOf(s);
      if (lx > 0 && lx + sz.w > rowW) { lx = 0; ly += rowH + ROW_GAP; rowH = 0; }
      nodes.push({ id: s.path, screen: s, x: lx, y: ly, ...sz, col: -1 });
      lx += sz.w + ROW_GAP;
      rowH = Math.max(rowH, sz.h);
    }
    width = Math.max(width, ...nodes.slice(first).map((n) => n.x + n.w));
    height = ly + rowH;
  }
  // Arches outside the cards push everything over: move the links and labels with the cards.
  const reach0 = Math.min(0, ...links.filter((l) => l.back).map((l) => l.arch - 20));
  const dx = down ? -reach0 : 0;
  const dy = down ? 0 : -reach0;
  if (!dx && !dy) return { nodes, links, labels, width, height, into, down };
  nodes.forEach((n) => { n.x += dx; n.y += dy; });
  return {
    nodes, width: width + dx, height: height + dy, into, down,
    labels: labels.map((l) => ({ ...l, x: l.x + dx, y: l.y + dy })),
    links: links.map((l) => ({
      ...l,
      d: l.d.replace(/(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/g, (_, px, py) => `${Number(px) + dx},${Number(py) + dy}`),
      mid: [l.mid[0] + dx, l.mid[1] + dy],
    })),
  };
}

function usePanZoom(box, size, content, key) {
  const [view, setView] = useState({ x: 24, y: 24, z: 1 });
  const [animate, setAnimate] = useState(false);
  const touched = useRef(false);
  // `all`: the whole map (the Fit button). Otherwise readable: the width fits when it can at a
  // size where the pictures still read, and a tall map starts at its top.
  const fit = useCallback((smooth = true, all = true) => {
    const pad = 32;
    if (!size.w || !content.width) return;
    const byW = (size.w - pad * 2) / content.width;
    const byH = (size.h - pad * 2) / Math.max(1, content.height);
    const whole = Math.min(1, byW, byH);
    const z = all || whole >= 0.72 ? Math.max(0.2, whole) : Math.max(0.6, Math.min(1, byW));
    const w = content.width * z;
    const h = content.height * z;
    setAnimate(smooth);
    setView({ x: w < size.w - pad * 2 ? (size.w - w) / 2 : pad, y: h < size.h - pad * 2 ? (size.h - h) / 2 : pad, z });
  }, [size.w, size.h, content.width, content.height]);
  // Fit on the first look at an app, and again while the map grows, until someone moves it.
  const lastKey = useRef(null);
  useEffect(() => {
    if (size.w < 100) return;
    if (lastKey.current !== key) { lastKey.current = key; touched.current = false; fit(false, false); return; }
    if (!touched.current) fit(true, false);
  }, [key, fit, size.w]);
  const zoomTo = (pick, cx = size.w / 2, cy = size.h / 2) => {
    touched.current = true;
    setView((v) => {
      const z = Math.max(0.2, Math.min(1.6, pick(v.z)));
      return { z, x: cx - (cx - v.x) * (z / v.z), y: cy - (cy - v.y) * (z / v.z) };
    });
  };
  const step = (up) => { setAnimate(true); zoomTo((z) => (up ? ZOOM_STEPS.find((x) => x > z + 0.001) ?? 1.5 : [...ZOOM_STEPS].reverse().find((x) => x < z - 0.001) ?? 0.2)); };
  return { view, setView, animate, setAnimate, fit, zoomTo, step, touched };
}

function FlowCanvas({ data, selected, onSelect, onOpen }) {
  const box = useRef(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const flow = useMemo(() => layoutFlow(data.screens, data.moves), [data.screens, data.moves]);
  const pz = usePanZoom(box, size, flow, data.app + data.period.days);
  const { view, setView, animate, setAnimate, fit, zoomTo, step, touched } = pz;
  const drag = useRef(null);
  const active = useRef(false);
  const [dragging, setDragging] = useState(false);
  const [hoverEdge, setHoverEdge] = useState(null);
  // Cards that arrive while an exploration fills the map in appear with a short pop.
  const known = useRef(null);
  const fresh = useMemo(() => {
    const ids = new Set(flow.nodes.map((n) => n.id));
    if (!known.current || known.current.app !== data.app) { known.current = { app: data.app, ids }; return new Set(); }
    const added = new Set([...ids].filter((id) => !known.current.ids.has(id)));
    known.current.ids = ids;
    return added;
  }, [flow.nodes, data.app]);

  useLayoutEffect(() => {
    if (!box.current || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    const wheel = (e) => {
      if (!active.current && !e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      setAnimate(false);
      touched.current = true;
      if (e.ctrlKey || e.metaKey) {
        const r = el.getBoundingClientRect();
        zoomTo((z) => z * Math.exp(-e.deltaY / 300), e.clientX - r.left, e.clientY - r.top);
      } else {
        setView((v) => ({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY }));
      }
    };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }); // eslint-disable-line react-hooks/exhaustive-deps
  // Bring a screen picked elsewhere (the panel, a problem) into view.
  useEffect(() => {
    if (selected.kind !== 'screen') return;
    const n = flow.nodes.find((x) => x.id === (flow.into[selected.path] || selected.path));
    if (!n) return;
    const left = view.x + n.x * view.z;
    const top = view.y + n.y * view.z;
    if (left < 8 || top < 8 || left + n.w * view.z > size.w - 8 || top + n.h * view.z > size.h - 8) {
      setAnimate(true);
      setView((v) => ({ ...v, x: size.w / 2 - (n.x + n.w / 2) * v.z, y: size.h / 2 - (n.y + n.h / 2) * v.z }));
    }
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps

  const down = (e) => {
    active.current = true;
    if (e.button !== 0 || e.target.closest('button')) return;
    drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const move = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 3) return;
    d.moved = true;
    touched.current = true;
    setDragging(true);
    setAnimate(false);
    setView((v) => ({ ...v, x: d.vx + dx, y: d.vy + dy }));
  };
  const up = () => {
    if (drag.current && !drag.current.moved) onSelect({ kind: 'app' });
    drag.current = null;
    setDragging(false);
  };
  const keys = (e) => {
    if (e.target !== e.currentTarget) return;
    if (e.key === '+' || e.key === '=') step(true);
    else if (e.key === '-') step(false);
    else if (e.key === '0') fit(true, true);
  };
  // A folded card (pages of one kind) stands for each of its pages.
  const sel = selected.kind === 'screen' ? (flow.into[selected.path] || selected.path) : null;
  const pathOf = (n) => n.screen.group?.rep || n.id;
  const hot = (l) => sel && (l.from === sel || l.to === sel);
  const width = (l) => Math.min(3.2, 1.2 + Math.log2(1 + (l.count || 0)) * 0.55);
  return (
    <Card className="flex h-[540px] @4xl:h-[clamp(580px,calc(100vh-270px),700px)] flex-col overflow-hidden p-0">
      <div ref={box} role="application" aria-label="App map. Drag to move, plus and minus keys to zoom, 0 to fit." tabIndex={0} onKeyDown={keys}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
        onFocus={() => { active.current = true; }} onBlur={() => { active.current = false; }} onPointerLeave={() => { if (document.activeElement !== box.current) active.current = false; }}
        className={cn('relative touch-none select-none overflow-hidden outline-none',
          'min-h-0 flex-1', dragging ? 'cursor-grabbing' : 'cursor-grab')}>
        {flow.nodes.length === 0 && <p className="absolute inset-0 m-0 flex items-center justify-center text-[13px] text-muted">No screens in this period.</p>}
        <div className="absolute left-0 top-0 origin-top-left" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.z})`, transition: animate ? 'transform 260ms cubic-bezier(.2,.8,.2,1)' : 'none', width: flow.width, height: flow.height }}>
          <svg className="absolute left-0 top-0 overflow-visible" width={flow.width} height={flow.height} aria-hidden="true">
            <defs>
              <marker id="tn-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0.5 L7.5,4 L0,7.5 z" fill="var(--tn-border-strong)" /></marker>
              <marker id="tn-arrow-hot" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0.5 L7.5,4 L0,7.5 z" fill="var(--tn-accent)" /></marker>
            </defs>
            {/* Moves back to an earlier screen (or within a column) show only for the selected
                screen, so the map reads left to right without arches over the cards. */}
            {[...flow.links].filter((l) => !l.back || hot(l)).sort((a, b) => Boolean(hot(a)) - Boolean(hot(b))).map((l) => {
              const on = hot(l) || hoverEdge === `${l.from}>${l.to}`;
              return (
                <g key={`${l.from}>${l.to}`}>
                  <path d={l.d} fill="none" stroke="transparent" strokeWidth={12} className="pointer-events-auto cursor-default"
                    onMouseEnter={() => setHoverEdge(`${l.from}>${l.to}`)} onMouseLeave={() => setHoverEdge(null)} />
                  <path d={l.d} fill="none" stroke={on ? 'var(--tn-accent)' : 'var(--tn-border-strong)'} strokeWidth={on ? Math.max(1.8, width(l)) : width(l)}
                    strokeDasharray={l.link ? '4 5' : undefined} strokeOpacity={sel && !on ? 0.55 : 1} strokeLinecap="round"
                    markerEnd={`url(#${on ? 'tn-arrow-hot' : 'tn-arrow'})`} className="pointer-events-none transition-[stroke] duration-150" />
                </g>
              );
            })}
          </svg>
          {flow.links.filter((l) => (hot(l) || hoverEdge === `${l.from}>${l.to}`) && (l.via?.length || l.link)).map((l) => (
            <span key={`label-${l.from}>${l.to}`} className="pointer-events-none absolute z-[2] -translate-x-1/2 -translate-y-1/2 whitespace-nowrap rounded-full border border-line bg-surface px-2 py-0.5 text-[11px] font-medium text-fg-2 shadow-card"
              style={{ left: l.mid[0], top: l.mid[1] }}>
              {l.link ? 'Linked, no test went there' : `“${l.via[0][0]}”${l.count > 1 ? `, ${l.count}×` : ''}`}
            </span>
          ))}
          {flow.labels.map((l) => (
            <span key={l.text} className="absolute whitespace-nowrap text-[12px] font-semibold text-muted" style={{ left: l.x, top: l.y }}>{l.text}</span>
          ))}
          {flow.nodes.map((n) => (
            <div key={n.id} className={cn('absolute', fresh.has(n.id) && 'animate-pop-in')} style={{ left: n.x, top: n.y, width: n.w, height: n.h }}>
              <ScreenCard n={n} selected={sel === n.id} onClick={() => onSelect({ kind: 'screen', path: pathOf(n) })} onOpen={() => onOpen(pathOf(n))} />
            </div>
          ))}
        </div>
      </div>
      <div className="flex min-h-11 shrink-0 items-center gap-4 border-0 border-t border-solid border-line px-3 py-1.5">
        <FlowLegend />
        <div className="flex shrink-0 items-center gap-0.5">
          <Button variant="subtle" size="icon-sm" onClick={() => step(false)} aria-label="Zoom out"><Minus /></Button>
          <span className="w-10 text-center text-xs tabular-nums text-muted" aria-live="polite">{Math.round(view.z * 100)}%</span>
          <Button variant="subtle" size="icon-sm" onClick={() => step(true)} aria-label="Zoom in"><Plus /></Button>
          <span className="mx-1 h-4 w-px bg-line" aria-hidden="true" />
          <Button variant="subtle" size="icon-sm" onClick={() => fit(true, true)} aria-label="Show the whole map" title="Show the whole map"><Maximize2 /></Button>
        </div>
      </div>
    </Card>
  );
}

function FlowLegend() {
  const item = (swatch, label) => <span className="flex items-center gap-1.5">{swatch}{label}</span>;
  const bar = (c) => <i className="block h-1 w-4 rounded-full" style={{ background: c }} aria-hidden="true" />;
  return (
    <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3.5 gap-y-1 text-[11px] text-muted">
      {item(bar(BAR.danger), 'Under 50%')}
      {item(bar(BAR.warning), '50 to 79%')}
      {item(bar(BAR.success), '80% and more')}
      {item(<i className="block h-2.5 w-4 rounded-[3px] border border-dashed border-faint" aria-hidden="true" />, 'No test opens it')}
      {item(<svg width="18" height="8" aria-hidden="true"><path d="M1,4 H15" stroke="var(--tn-border-strong)" strokeWidth="1.6" /><path d="M13,1 L17,4 L13,7 z" fill="var(--tn-border-strong)" /></svg>, 'A move people made')}
      {item(<AlertTriangle className="size-3 text-danger-text" aria-hidden="true" />, 'Open problems')}
      {item(<FigmaLogo className="size-3" />, 'Design linked')}
    </div>
  );
}

const NODE = 'group flex h-full w-full flex-col overflow-hidden rounded-[12px] border bg-surface p-0 text-left shadow-card transition-[border-color,box-shadow] duration-150 focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-accent-ring';

function ScreenCard({ n, selected, onClick, onOpen }) {
  const s = n.screen;
  const unvisited = s.state === 'unvisited';
  const tone = toneOf(s.pct);
  const probs = (s.problems?.high || 0) + (s.problems?.medium || 0) + (s.problems?.low || 0);
  const platforms = s.platforms || [];
  const group = s.group;
  return (
    <div className="group/card relative h-full">
      {/* Pages of one kind: the cards of the others peek out behind the first. */}
      {group && <>
        <span aria-hidden="true" className={cn('absolute inset-x-3 -bottom-[10px] top-3 rounded-[12px] border bg-surface', unvisited ? 'border-dashed border-faint' : 'border-line')} />
        <span aria-hidden="true" className={cn('absolute inset-x-1.5 -bottom-[5px] top-1.5 rounded-[12px] border bg-surface', unvisited ? 'border-dashed border-faint' : 'border-line')} />
      </>}
      <button type="button" onClick={onClick} onDoubleClick={onOpen} aria-pressed={selected} aria-label={`${screenName(s)}, ${s.path}`}
        className={cn(NODE, 'relative', selected ? 'border-accent ring-1 ring-accent' : unvisited ? 'border-dashed border-faint hover:border-fg-2' : 'border-line hover:border-line-strong')}>
        {n.img > 0 && (
          <span className="relative block w-full shrink-0 overflow-hidden border-0 border-b border-solid border-line bg-sunken" style={{ height: n.img }}>
            <img src={s.capture.url} alt="" loading="lazy" draggable={false} className="block h-full w-full object-cover object-top" />
            {probs > 0 && (
              <span className="absolute right-1.5 top-1.5 inline-flex h-5 items-center gap-1 rounded-full border border-line bg-surface px-1.5 text-[11px] font-semibold text-danger-text shadow-card" title={`${plural(probs, 'open problem')}`}>
                <AlertTriangle className="size-3" aria-hidden="true" />{probs}
              </span>
            )}
          </span>
        )}
        <span className="flex min-h-0 flex-1 flex-col justify-center gap-1 px-2.5 py-2">
          <span className="flex shrink-0 items-center gap-1.5">
            {n.img === 0 && <AppWindow className={cn('size-3.5 shrink-0', unvisited ? 'text-faint' : 'text-muted')} aria-hidden="true" />}
            <span className={cn('min-w-0 flex-1 truncate text-[12.5px] font-semibold', unvisited ? 'text-fg-2' : 'text-fg')}>{screenName(s)}</span>
            {!unvisited && <span className={cn('shrink-0 text-[12px] font-bold tabular-nums', TEXT[tone])}>{s.pct == null ? '–' : `${s.pct}%`}</span>}
          </span>
          {!n.tall && (
            <span className="flex min-w-0 shrink-0 items-center gap-1.5">
              <span className="min-w-0 truncate font-mono text-[11px] text-muted" title={group ? group.members.join('\n') : s.path}>{group ? s.path.replaceAll(':id', '…') : s.path}</span>
              {group && <span className="ml-auto shrink-0 rounded-full bg-muted-bg px-1.5 text-[10.5px] font-semibold tabular-nums text-fg-2" title={`${group.visited} of ${group.count} opened by tests`}>{plural(group.count, 'page')}</span>}
            </span>
          )}
          <span className="flex h-4 shrink-0 items-center gap-1.5">
            <span className="block h-1 min-w-0 flex-1 overflow-hidden rounded-full bg-muted-bg" aria-hidden="true">
              {!unvisited && <span className="block h-full rounded-full" style={{ width: `${Math.max(s.pct || 0, s.pct ? 4 : 0)}%`, background: BAR[tone] }} />}
            </span>
            {platforms.includes('ios') && <AppleLogo className="size-3 shrink-0 text-fg-2" />}
            {platforms.includes('android') && <AndroidLogo className="size-3 shrink-0" />}
            {s.design && <span className={cn('inline-flex shrink-0 items-center gap-0.5 text-[10.5px] font-semibold', s.design.differences ? 'text-danger-text' : 'text-muted')} title={s.design.differences ? `${plural(s.design.differences, 'difference')} from the design` : 'Design linked'}><FigmaLogo className="size-3" />{s.design.differences || ''}</span>}
            {n.img === 0 && probs > 0 && <span className="inline-flex shrink-0 items-center gap-0.5 text-[10.5px] font-semibold text-danger-text"><AlertTriangle className="size-3" aria-hidden="true" />{probs}</span>}
            {unvisited && <span className="shrink-0 text-[10.5px] font-medium text-muted">{s.explored ? 'Explored' : group ? 'No test opens them' : 'Not opened'}</span>}
          </span>
        </span>
      </button>
      <button type="button" onClick={onOpen} aria-label={`Open ${screenName(s)}`} title="Open the screen"
        className="absolute -right-2.5 -top-2.5 hidden size-6 items-center justify-center rounded-full border border-line-strong bg-surface text-muted shadow-card hover:text-fg focus-visible:flex group-hover/card:flex">
        <Maximize2 className="size-3" aria-hidden="true" />
      </button>
    </div>
  );
}

