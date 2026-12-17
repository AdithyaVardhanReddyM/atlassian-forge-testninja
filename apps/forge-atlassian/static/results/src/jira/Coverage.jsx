// The coverage map on the TestNinja page in Jira (coverage.py in the backend).
//
// Where the team's tests go in the app, and where they never go, worked out from every run's own
// steps: no extra browsing. The canvas reads left to right: the app, its areas (the first part
// of the address), its screens. Each screen shows the share of its interactions the tests tried:
// a button clicked, a field filled in and sent empty, a switch turned on and off, two values
// picked in a dropdown. Screens a tested screen links to that no test opened hang beside it,
// dashed. The panel on the right shows what is selected (the app, an area or a screen): its
// controls, its gaps ranked, the tests that reach it. Gaps can be covered by TestNinja (it
// explores and proposes tests into a suite), listed in a Jira work item, and the whole map
// published to Confluence, where TestNinja keeps the page current after runs.
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import * as Tabs from '@radix-ui/react-tabs';
import {
  AlertTriangle, AppWindow, ArrowDownRight, ArrowUpRight, BookOpen, Bug, Check, ChevronDown, ChevronRight, CircleCheck, CircleDashed, CircleSlash, Contrast,
  ExternalLink, Folder, GitPullRequest, Info, ListChecks, Map as MapIcon, Maximize2, Minus, MonitorSmartphone, Plus, Route, Sparkles, SquareCheck, Waypoints,
} from 'lucide-react';
import { coverageTask, coverGaps, getCoverage, listSuites, publishCoverage } from '../api.js';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Tooltip } from '@/components/ui/overlays';
import { ChromeLogo, EdgeLogo, FirefoxLogo, HostLogo } from '@/components/brands';
import { Message, Skeleton, StatusMark, STATUS } from '@/components/kit';
import { ago, cn, openLink, plural } from '@/lib/utils';
import { ProblemList } from './Problems.jsx';

// ---------------------------------------------------------------- shared bits

export const toneOf = (pct) => (pct == null ? 'none' : pct < 50 ? 'danger' : pct < 80 ? 'warning' : 'success');
const BAR = { danger: 'var(--tn-danger)', warning: 'var(--tn-warning)', success: 'var(--tn-success)', none: 'var(--tn-border-strong)' };
const TEXT = { danger: 'text-danger-text', warning: 'text-warning-text', success: 'text-success-text', none: 'text-muted' };
const BROWSER = { chrome: ChromeLogo, firefox: FirefoxLogo, edge: EdgeLogo };
const BROWSER_NAME = { chrome: 'Chrome', firefox: 'Firefox', edge: 'Edge' };
const ROLE = {
  button: 'Button', link: 'Link', menuitem: 'Menu item', tab: 'Tab', treeitem: 'Tree item', radio: 'Option', menuitemradio: 'Menu option',
  textbox: 'Text field', searchbox: 'Search field', spinbutton: 'Number field', checkbox: 'Checkbox', switch: 'Switch',
  menuitemcheckbox: 'Menu checkbox', combobox: 'Dropdown', listbox: 'List', slider: 'Slider',
};
const roleWord = (c) => (c.kind === 'upload' ? 'File upload' : c.kind === 'external' ? 'Link to another site' : ROLE[c.role] || 'Control');
export const RULES = 'A control counts as covered when the tests did everything a person can do with it: a button or link clicked, a field filled in and also sent empty, a switch turned on and off, two different values picked in a dropdown. The app’s figure counts only the screens tests reach.';

function Bar({ pct, className }) {
  const tone = toneOf(pct);
  return (
    <span className={cn('block h-1 w-full overflow-hidden rounded-full bg-muted-bg', className)} aria-hidden="true">
      <span className="block h-full rounded-full transition-[width] duration-500" style={{ width: `${Math.max(pct || 0, pct ? 3 : 0)}%`, background: BAR[tone] }} />
    </span>
  );
}

function Pct({ pct, className }) {
  return <span className={cn('font-bold tabular-nums', TEXT[toneOf(pct)], className)}>{pct == null ? '–' : `${pct}%`}</span>;
}

// The state of one control, as a small shape: dashed ring (not covered), half disc (partly),
// check (covered), slashed ring (not measured).
function ControlMark({ state, className }) {
  const props = { className: cn('size-4 shrink-0', className), 'aria-hidden': true };
  if (state === 'covered') return <CircleCheck {...props} className={cn(props.className, 'text-success-text')} />;
  if (state === 'partial') return <Contrast {...props} className={cn(props.className, 'text-warning-text')} />;
  if (state === 'not_measured') return <CircleSlash {...props} className={cn(props.className, 'text-faint')} />;
  return <CircleDashed {...props} className={cn(props.className, 'text-danger-text')} />;
}

// ["Never filled in", "Only “Newest” picked"] -> "never filled in, only “Newest” picked": only the
// first letter of each part changes, so picked values and names keep their case.
export const clause = (parts) => parts.map((x) => x.charAt(0).toLowerCase() + x.slice(1)).join(', ');

const STATE_WORD = { covered: 'Covered', partial: 'Partly covered', none: 'Not covered', not_measured: 'Not measured', unvisited: 'Not opened' };

// ---------------------------------------------------------------- the view

export default function Coverage({ project, site, onOpenSuite, filter }) {
  const [days, setDays] = useState('30');
  const [app, setApp] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [selected, setSelected] = useState({ kind: 'app' });
  const [tab, setTab] = useState('overview');
  const [picked, setPicked] = useState(() => new Set());
  const [published, setPublished] = useState(null);
  const [publishing, setPublishing] = useState(false);

  const load = useCallback(() => {
    setError(null);
    return getCoverage(app, Number(days), project).then((d) => { setData(d); if (d.app && d.app !== app) setApp(d.app); })
      .catch((e) => setError(e.message));
  }, [app, days, project]);
  useEffect(() => { setData(null); load(); }, [load]);
  useEffect(() => { setSelected({ kind: 'app' }); setPicked(new Set()); setPublished(null); }, [app, project]);

  const byPath = useMemo(() => Object.fromEntries((data?.screens || []).map((s) => [s.path, s])), [data]);
  const publish = async () => {
    setPublishing(true);
    try { setPublished(await publishCoverage(data.app, Number(days), project)); setError(null); } catch (e) { setError(e.message); } finally { setPublishing(false); }
  };

  if (error && !data) return <div className="flex flex-col gap-4">{filter && <div>{filter}</div>}<Message tone="danger" title="The coverage map could not load">{error}</Message></div>;
  if (!data) {
    return (
      <div className="flex flex-col gap-4">
        <div className="flex items-center gap-3">{filter}<Skeleton className="h-9 w-56" /></div>
        <div className="grid grid-cols-2 gap-4 @4xl:grid-cols-4"><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /></div>
        <div className="grid gap-4 @4xl:grid-cols-[minmax(0,1fr)_320px] @6xl:grid-cols-[minmax(0,1fr)_360px]"><Skeleton className="h-[440px]" /><Skeleton className="h-[440px]" /></div>
      </div>
    );
  }
  if (!data.app) return <div className="flex flex-col gap-4">{filter && <div>{filter}</div>}<EmptyMap project={project} /></div>;

  const s = data.summary;
  const appOptions = data.apps.map((a) => ({ value: a.id, label: a.label, hint: plural(a.screens, 'screen'), icon: a.host === 'web' ? <AppWindow className="size-4 text-muted" aria-hidden="true" /> : <HostLogo host={a.host} className="size-4" /> }));
  const select = (sel) => { setSelected(sel); if (tab === 'tests' && sel.kind === 'screen' && byPath[sel.path]?.state === 'unvisited') setTab('overview'); };

  return (
    <section className="flex flex-col gap-4" aria-label="Coverage map">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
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
        </div>
        <span className="ml-auto flex items-center gap-2">
          {published && <Button variant="link" size="sm" onClick={(e) => openLink(e, published.url)}>Open the page<ExternalLink aria-hidden="true" /></Button>}
          <Button loading={publishing} onClick={publish} title="Write this map to a Confluence page that TestNinja keeps current after runs">
            {!publishing && <BookOpen aria-hidden="true" />}{published || data.published ? 'Update the Confluence page' : 'Publish to Confluence'}
          </Button>
        </span>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      <div className="grid grid-cols-2 gap-4 @4xl:grid-cols-4">
        <Tile icon={<Waypoints />} label="Interactions tested" info={RULES}
          value={s.pct == null ? '–' : <><span className="mr-1 text-[15px] font-semibold text-muted">up to</span>{s.pct}%</>}
          foot={<Delta value={s.pct} previous={s.previous} period={data.period.days} />} />
        <Tile icon={<Route />} label="Screens reached" value={<>{s.reached}<span className="text-[17px] font-semibold text-muted"> of {s.known}</span></>}
          foot={<span className="text-xs text-muted">{s.known - s.reached ? `${plural(s.known - s.reached, 'screen')} no test opened` : 'Every known screen'}</span>} />
        <Tile icon={<CircleDashed />} label="Gaps" value={s.gaps}
          foot={<span className="text-xs text-fg-2">{s.high ? <><strong className="font-semibold text-danger-text">{s.high}</strong> to cover first</> : 'None stand out'}</span>} />
        <Tile icon={<ListChecks />} label="Reached, nothing checked" value={s.unchecked}
          foot={<span className="text-xs text-muted">{plural(s.runs, 'run')} and {plural(s.tests, 'test')} read</span>} />
      </div>

      <div className="grid items-start gap-4 @4xl:grid-cols-[minmax(0,1fr)_320px] @6xl:grid-cols-[minmax(0,1fr)_360px]">
        <Canvas data={data} selected={selected} onSelect={select} />
        <Inspector data={data} byPath={byPath} selected={selected} onSelect={select} tab={tab} setTab={setTab}
          picked={picked} setPicked={setPicked} project={project} site={site} onOpenSuite={onOpenSuite} days={Number(days)} />
      </div>
    </section>
  );
}

function EmptyMap({ project }) {
  return (
    <Card className="flex flex-col items-center gap-2 px-6 py-14 text-center">
      <MapIcon className="size-8 text-muted" aria-hidden="true" />
      <h2 className="m-0 text-[17px] font-semibold">No coverage map yet{project ? ` for ${project}` : ''}</h2>
      <p className="m-0 max-w-[480px] text-[13px] leading-5 text-muted">
        The map builds itself from TestNinja’s runs: every screen the tester opens and every button, field and switch it uses. Run TestNinja on a work item, a pull request or a test suite, and the map appears here.
      </p>
    </Card>
  );
}

export function Tile({ icon, label, value, foot, info }) {
  return (
    <Card className="flex min-w-0 flex-col gap-1.5 p-4">
      <span className="flex items-center gap-1.5 text-xs font-medium text-muted [&_svg]:size-3.5">{icon}{label}
        {info && <Tooltip content={<span className="block max-w-[280px] leading-5">{info}</span>}><button type="button" className="ml-auto inline-flex border-0 bg-transparent p-0 text-faint hover:text-fg" aria-label="How coverage is counted"><Info /></button></Tooltip>}
      </span>
      <span className="text-[28px] font-bold leading-8 tracking-[-0.02em] tabular-nums text-fg">{value}</span>
      {foot}
    </Card>
  );
}

export function Delta({ value, previous, period }) {
  if (value == null || previous == null) return <span className="text-xs text-muted">No earlier period to compare</span>;
  const d = value - previous;
  if (!d) return <span className="text-xs text-muted">Same as the {period} days before</span>;
  const Arrow = d > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span className="flex items-center gap-1 text-xs">
      <span className={cn('inline-flex items-center gap-0.5 font-semibold', d > 0 ? 'text-success-text' : 'text-danger-text')}><Arrow className="size-3.5" aria-hidden="true" />{Math.abs(d)} pts</span>
      <span className="text-muted">vs {period} days before</span>
    </span>
  );
}

// ---------------------------------------------------------------- the canvas

const W = { app: 212, area: 196, screen: 236 };
const H = { app: 96, area: 88, screen: 112, ghost: 76 };
const GAP_X = 64;
const ROW = 128;
const GHOST_ROW = 88;
const TRUNK = 30;                 // where a parent's links turn down, right of the parent
const ZOOM_STEPS = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5];

// A link as a trunk and branch with rounded corners: right from the parent, down the shared
// trunk, right into the child. Siblings share one trunk, so a tall map stays orderly.
function elbow(a, b, trunkX) {
  const x1 = a.x + a.w;
  const y1 = a.y + a.h / 2;
  const x2 = b.x;
  const y2 = b.y + b.h / 2;
  const dy = y2 - y1;
  if (Math.abs(dy) < 1) return `M${x1},${y1} H${x2}`;
  const dir = Math.sign(dy);
  const r = Math.min(10, Math.abs(dy) / 2, trunkX - x1, x2 - trunkX);
  return `M${x1},${y1} H${trunkX - r} Q${trunkX},${y1} ${trunkX},${y1 + dir * r} V${y2 - dir * r} Q${trunkX},${y2} ${trunkX + r},${y2} H${x2}`;
}

// A readable name for a screen with no heading: the last part of its address.
export function screenName(s) {
  if (s.title) return s.title;
  const seg = (s.path || '').split(/[#/]/).filter((x) => x && x !== ':id').pop();
  return seg ? seg.replace(/[-_]+/g, ' ').replace(/^./, (c) => c.toUpperCase()) : 'Home';
}

// "Delete …" (a control repeated on each row of a list) reads "Delete" with a quiet note.
function ControlName({ name }) {
  if (!name?.endsWith(' …')) return name;
  return <>{name.slice(0, -2)}<span className="ml-1.5 text-xs font-normal text-muted">each row</span></>;
}

// A parent card sits in the middle of its children; beside the first ones when they run long,
// so the top of a tall map reads first.
const parentY = (top, bottom, h) => Math.round(bottom - top > ROW * 4 ? top + H.screen / 2 - h / 2 + ROW / 2 : (top + bottom) / 2 - h / 2);

// Positions for every card and the links between them, from what is expanded.
function layoutTree(data, expanded, collapsed) {
  const screens = data.screens;
  const ghostsOf = {};
  for (const s of screens) if (s.state === 'unvisited' && s.parent) (ghostsOf[s.parent] ||= []).push(s);
  const placed = screens.filter((s) => !(s.state === 'unvisited' && s.parent));
  const usesAreas = placed.some((s) => s.area);
  const x = { app: 0, area: W.app + GAP_X };
  x.screen = usesAreas ? x.area + W.area + GAP_X : x.area;
  x.ghost = x.screen + W.screen + 56;
  const groups = [];
  const areaById = Object.fromEntries(data.areas.map((a) => [a.id, a]));
  const seenAreas = new Set();
  const order = (s) => [s.state === 'unvisited' ? 1 : 0, s.path];
  const sorted = [...placed].sort((a, b) => (order(a)[0] - order(b)[0]) || order(a)[1].localeCompare(order(b)[1]));
  for (const s of sorted) {
    if (!s.area) groups.push({ type: 'screen', screen: s, key: s.path });
    else if (!seenAreas.has(s.area)) {
      seenAreas.add(s.area);
      groups.push({ type: 'area', area: areaById[s.area] || { id: s.area, label: s.area }, screens: sorted.filter((x2) => x2.area === s.area), key: s.area });
    }
  }
  groups.sort((a, b) => {
    const pa = a.type === 'area' ? (a.screens[0]?.path || '') : a.screen.path;
    const pb = b.type === 'area' ? (b.screens[0]?.path || '') : b.screen.path;
    const ua = a.type === 'screen' && a.screen.state === 'unvisited' ? 1 : 0;
    const ub = b.type === 'screen' && b.screen.state === 'unvisited' ? 1 : 0;
    return ua - ub || pa.localeCompare(pb);
  });
  const nodes = [];
  const links = [];
  let y = 0;
  const placeScreen = (s, parentId) => {
    const ghosts = expanded.has(s.path) ? (ghostsOf[s.path] || []) : [];
    const h = s.state === 'unvisited' ? H.ghost : H.screen;
    nodes.push({ id: `s:${s.path}`, kind: 'screen', screen: s, x: x.screen, y, w: W.screen, h, ghosts: (ghostsOf[s.path] || []).length });
    links.push({ from: parentId, to: `s:${s.path}`, dashed: s.state === 'unvisited' });
    ghosts.forEach((g, i) => {
      nodes.push({ id: `s:${g.path}`, kind: 'ghost', screen: g, x: x.ghost, y: y + i * GHOST_ROW, w: W.screen, h: H.ghost });
      links.push({ from: `s:${s.path}`, to: `s:${g.path}`, dashed: true });
    });
    y += Math.max(s.state === 'unvisited' ? GHOST_ROW + 8 : ROW, ghosts.length * GHOST_ROW + 12);
  };
  for (const g of groups) {
    if (g.type === 'screen') { placeScreen(g.screen, 'app'); continue; }
    const id = `a:${g.area.id}`;
    const top = y;
    if (collapsed.has(g.area.id)) {
      nodes.push({ id, kind: 'area', area: g.area, x: x.area, y, w: W.area, h: H.area, count: g.screens.length, collapsed: true });
      links.push({ from: 'app', to: id });
      y += ROW;
      continue;
    }
    for (const s of g.screens) placeScreen(s, id);
    const lastNode = [...nodes].reverse().find((n) => n.kind === 'screen');
    const bottom = lastNode ? lastNode.y + lastNode.h : top + H.area;
    nodes.push({ id, kind: 'area', area: g.area, x: x.area, y: parentY(top, bottom, H.area), w: W.area, h: H.area, count: g.screens.length });
    links.push({ from: 'app', to: id });
  }
  const tops = nodes.filter((n) => links.some((l) => l.from === 'app' && l.to === n.id));
  const minY = Math.min(...tops.map((n) => n.y), 0);
  const maxY = Math.max(...tops.map((n) => n.y + n.h), H.app);
  nodes.push({ id: 'app', kind: 'app', x: x.app, y: parentY(minY, maxY, H.app), w: W.app, h: H.app });
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const width = Math.max(...nodes.map((n) => n.x + n.w));
  const height = Math.max(...nodes.map((n) => n.y + n.h));
  return { nodes, links: links.map((l) => ({ ...l, a: byId[l.from], b: byId[l.to] })).filter((l) => l.a && l.b), width, height, ghostsOf };
}

export function Canvas({ data, selected, onSelect }) {
  const box = useRef(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState({ x: 24, y: 24, z: 1 });
  const [animate, setAnimate] = useState(false);
  const drag = useRef(null);
  const active = useRef(false);
  const [dragging, setDragging] = useState(false);
  const ghostParents = useMemo(() => [...new Set(data.screens.filter((s) => s.state === 'unvisited' && s.parent).map((s) => s.parent))], [data]);
  const [expanded, setExpanded] = useState(() => new Set());
  const [collapsed, setCollapsed] = useState(() => new Set());
  const opened = useRef(null);
  useEffect(() => {
    // Once the canvas has a size: open the dashed "not opened" screens when there are only a
    // few and their column fits at a readable size; fold big areas.
    if (size.w < 100 || opened.current === data.app + data.period.days) return;
    opened.current = data.app + data.period.days;
    const few = data.screens.filter((s) => s.state === 'unvisited' && s.parent).length <= 6;
    const placed = data.screens.filter((s) => !(s.state === 'unvisited' && s.parent));
    const usesAreas = placed.some((s) => s.area);
    const withGhosts = W.app + GAP_X + (usesAreas ? W.area + GAP_X : 0) + W.screen + 56 + W.screen;
    setExpanded(new Set(few && (size.w - 56) / withGhosts >= 0.75 ? ghostParents : []));
    setCollapsed(new Set(placed.length > 16 ? data.areas.filter((a) => a.screens.length > 3).map((a) => a.id) : []));
  }, [data, ghostParents, size.w]);
  const tree = useMemo(() => layoutTree(data, expanded, collapsed), [data, expanded, collapsed]);

  useLayoutEffect(() => {
    if (!box.current || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);
  // Fit the width (readable, the top of the map first), or everything (the Fit button).
  const fit = useCallback((all = true, smooth = true) => {
    const pad = 28;
    const byWidth = (size.w - pad * 2) / tree.width;
    const z = all ? Math.max(0.4, Math.min(1, byWidth, (size.h - pad * 2) / tree.height)) : Math.max(0.6, Math.min(1, byWidth));
    const x = Math.max(pad, (size.w - tree.width * z) / 2);
    const y = tree.height * z < size.h - pad * 2 ? (size.h - tree.height * z) / 2 : pad;
    setAnimate(smooth);
    setView({ x, y, z });
  }, [size, tree.width, tree.height]);
  const fitted = useRef(null);
  useEffect(() => {
    if (size.w < 100 || opened.current !== data.app + data.period.days
        || fitted.current === data.app + data.period.days) return;
    fitted.current = data.app + data.period.days;
    fit(false, false);
  }, [data, fit, size.w, tree.width]);

  // Bring the selected screen into view when it was picked from the panel.
  useEffect(() => {
    if (selected.kind !== 'screen') return;
    const s = data.screens.find((x) => x.path === selected.path);
    if (s?.state === 'unvisited' && s.parent && !expanded.has(s.parent)) setExpanded((e) => new Set([...e, s.parent]));
    if (s?.area && collapsed.has(s.area)) setCollapsed((c) => { const n = new Set(c); n.delete(s.area); return n; });
    const n = tree.nodes.find((x) => x.id === `s:${selected.path}`);
    if (!n) return;
    const left = view.x + n.x * view.z;
    const top = view.y + n.y * view.z;
    if (left < 8 || top < 8 || left + n.w * view.z > size.w - 8 || top + n.h * view.z > size.h - 8) {
      setAnimate(true);
      setView((v) => ({ ...v, x: size.w / 2 - (n.x + n.w / 2) * v.z, y: size.h / 2 - (n.y + n.h / 2) * v.z }));
    }
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps

  const zoomTo = (pick, cx = size.w / 2, cy = size.h / 2) => {
    setView((v) => {
      const z = Math.max(0.4, Math.min(1.6, pick(v.z)));
      return { z, x: cx - (cx - v.x) * (z / v.z), y: cy - (cy - v.y) * (z / v.z) };
    });
  };
  const zoomBy = (factor, cx, cy) => zoomTo((z) => z * factor, cx, cy);
  // The buttons and keys move between fixed steps (100%, 110%, 125%…), never to 101%.
  const step = (up) => {
    setAnimate(true);
    zoomTo((z) => (up ? ZOOM_STEPS.find((x) => x > z + 0.001) ?? 1.5 : [...ZOOM_STEPS].reverse().find((x) => x < z - 0.001) ?? 0.4));
  };
  // Opening a screen's "not opened" links slides them into view when they land off the right.
  const toggleGhosts = (n) => {
    const opening = !expanded.has(n.screen.path);
    setExpanded((e) => { const x2 = new Set(e); if (x2.has(n.screen.path)) x2.delete(n.screen.path); else x2.add(n.screen.path); return x2; });
    if (opening) {
      const right = view.x + (n.x + n.w + 56 + W.screen + 16) * view.z;
      if (right > size.w) { setAnimate(true); setView((v) => ({ ...v, x: v.x - (right - size.w) })); }
    }
  };
  useEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    const wheel = (e) => {
      // The page scrolls past the map until someone clicks into it (as embedded maps do);
      // then the wheel moves the map, and ctrl or cmd with the wheel zooms.
      if (!active.current && !e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      setAnimate(false);
      if (e.ctrlKey || e.metaKey) {
        const r = el.getBoundingClientRect();
        zoomBy(Math.exp(-e.deltaY / 300), e.clientX - r.left, e.clientY - r.top);
      } else {
        setView((v) => ({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY }));
      }
    };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }); // eslint-disable-line react-hooks/exhaustive-deps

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
    setDragging(true);
    setAnimate(false);
    setView((v) => ({ ...v, x: d.vx + dx, y: d.vy + dy }));
  };
  const up = () => {
    if (drag.current && !drag.current.moved) onSelect({ kind: 'app' });
    drag.current = null;
    setDragging(false);
  };
  const key = (e) => {
    if (e.target !== e.currentTarget) return;
    if (e.key === '+' || e.key === '=') step(true);
    else if (e.key === '-') step(false);
    else if (e.key === '0') fit(true);
  };

  const isSel = (n) => (n.kind === 'app' && selected.kind === 'app') || (n.kind === 'area' && selected.kind === 'area' && selected.id === n.area.id)
    || ((n.kind === 'screen' || n.kind === 'ghost') && selected.kind === 'screen' && selected.path === n.screen.path);
  const onPath = (l) => {
    if (selected.kind === 'screen') {
      const s = tree.nodes.find((n) => n.id === `s:${selected.path}`);
      if (!s) return false;
      const chain = new Set([s.id]);
      let cur = s.id;
      for (let i = 0; i < 4; i += 1) { const up2 = tree.links.find((x) => x.to === cur); if (!up2) break; chain.add(up2.from); cur = up2.from; }
      return chain.has(l.from) && chain.has(l.to);
    }
    if (selected.kind === 'area') return l.to === `a:${selected.id}` || l.from === `a:${selected.id}`;
    return false;
  };

  return (
    <Card className="flex h-[540px] @4xl:h-[clamp(580px,calc(100vh-270px),700px)] flex-col overflow-hidden p-0">
      <div ref={box} role="application" aria-label="Coverage map canvas. Drag to move, use the plus and minus keys to zoom." tabIndex={0} onKeyDown={key}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
        onFocus={() => { active.current = true; }} onBlur={() => { active.current = false; }} onPointerLeave={() => { if (document.activeElement !== box.current) active.current = false; }}
        className={cn('relative min-h-0 flex-1 touch-none select-none overflow-hidden outline-none', dragging ? 'cursor-grabbing' : 'cursor-grab')}>
        <div className="absolute left-0 top-0 origin-top-left" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.z})`, transition: animate ? 'transform 240ms cubic-bezier(.2,.8,.2,1)' : 'none', width: tree.width, height: tree.height }}>
          <svg className="pointer-events-none absolute left-0 top-0 overflow-visible" width={tree.width} height={tree.height} aria-hidden="true">
            {/* The selected path is drawn last, so it runs on top of the shared trunks. */}
            {tree.links.map((l) => ({ l, hot: onPath(l) })).sort((p, q) => p.hot - q.hot).map(({ l, hot }) => (
              <path key={`${l.from}>${l.to}`} d={elbow(l.a, l.b, l.a.x + l.a.w + (l.b.kind === 'ghost' ? 28 : TRUNK))} fill="none"
                stroke={hot ? 'var(--tn-accent)' : 'var(--tn-border-strong)'} strokeWidth={hot ? 1.6 : 1.2} strokeDasharray={l.dashed ? '4 4' : undefined}
                strokeLinejoin="round" />
            ))}
          </svg>
          {tree.nodes.map((n) => (
            <div key={n.id} className="absolute" style={{ left: n.x, top: n.y, width: n.w, height: n.h }}>
              {n.kind === 'app' && <AppNode data={data} selected={isSel(n)} onClick={() => onSelect({ kind: 'app' })} />}
              {n.kind === 'area' && <AreaNode area={n.area} count={n.count} collapsed={n.collapsed} selected={isSel(n)}
                onClick={() => onSelect({ kind: 'area', id: n.area.id })}
                onToggle={() => setCollapsed((c) => { const x2 = new Set(c); if (x2.has(n.area.id)) x2.delete(n.area.id); else x2.add(n.area.id); return x2; })} />}
              {(n.kind === 'screen' || n.kind === 'ghost') && (
                <ScreenNode s={n.screen} ghosts={n.ghosts} open={expanded.has(n.screen.path)} selected={isSel(n)}
                  onClick={() => onSelect({ kind: 'screen', path: n.screen.path })}
                  onToggle={() => toggleGhosts(n)} />
              )}
            </div>
          ))}
        </div>
      </div>
      {/* The legend and the zoom sit in a strip under the map, so they never cover a card. */}
      <div className="flex min-h-11 shrink-0 items-center gap-4 border-0 border-t border-solid border-line px-3 py-1.5">
        <Legend />
        <div className="flex shrink-0 items-center gap-0.5">
          <Button variant="subtle" size="icon-sm" onClick={() => step(false)} aria-label="Zoom out"><Minus /></Button>
          <span className="w-10 text-center text-xs tabular-nums text-muted" aria-live="polite">{Math.round(view.z * 100)}%</span>
          <Button variant="subtle" size="icon-sm" onClick={() => step(true)} aria-label="Zoom in"><Plus /></Button>
          <span className="mx-1 h-4 w-px bg-line" aria-hidden="true" />
          <Button variant="subtle" size="icon-sm" onClick={() => fit(true)} aria-label="Show the whole map" title="Show the whole map"><Maximize2 /></Button>
        </div>
      </div>
    </Card>
  );
}

function Legend() {
  const item = (swatch, label) => <span className="flex items-center gap-1.5">{swatch}{label}</span>;
  const bar = (c) => <i className="block h-1 w-4 rounded-full" style={{ background: c }} aria-hidden="true" />;
  return (
    <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3.5 gap-y-1 text-[11px] text-muted">
      {item(bar(BAR.danger), 'Under 50%')}
      {item(bar(BAR.warning), '50 to 79%')}
      {item(bar(BAR.success), '80% and more')}
      {item(<i className="block h-2.5 w-4 rounded-[3px] border border-dashed border-faint" aria-hidden="true" />, 'Not opened by a test')}
    </div>
  );
}

const NODE = 'group flex h-full w-full flex-col rounded-[12px] border bg-surface text-left shadow-card transition-[border-color,box-shadow] duration-150 focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-accent-ring';
const nodeBorder = (selected, dashed) => (selected ? 'border-accent ring-1 ring-accent' : dashed ? 'border-dashed border-faint hover:border-fg-2' : 'border-line hover:border-line-strong');

function AppNode({ data, selected, onClick }) {
  const a = data.appInfo;
  return (
    <button type="button" onClick={onClick} className={cn(NODE, 'gap-2 px-3.5 py-3', nodeBorder(selected))} aria-pressed={selected}>
      <span className="flex items-center gap-2">
        {a.host === 'web' ? <AppWindow className="size-4 text-muted" aria-hidden="true" /> : <HostLogo host={a.host} className="size-4" />}
        <span className="min-w-0 flex-1 truncate text-[14px] font-semibold text-fg">{a.label}</span>
        <Pct pct={data.summary.pct} className="text-[15px]" />
      </span>
      <span className="text-xs text-muted">App, {plural(data.summary.reached, 'screen')} reached</span>
      <Bar pct={data.summary.pct} className="mt-auto" />
    </button>
  );
}

function AreaNode({ area, count, collapsed, selected, onClick, onToggle }) {
  return (
    <div className="relative h-full">
      <button type="button" onClick={onClick} className={cn(NODE, 'gap-2 px-3.5 py-3', nodeBorder(selected))} aria-pressed={selected}>
        <span className="flex items-center gap-2 pr-6">
          <Folder className="size-4 text-muted" aria-hidden="true" />
          <span className="min-w-0 flex-1 truncate text-[14px] font-semibold text-fg">{area.label}</span>
          <Pct pct={area.pct} className="text-[14px]" />
        </span>
        <span className="text-xs text-muted">Area, {plural(count, 'screen')}</span>
        <Bar pct={area.pct} className="mt-auto" />
      </button>
      <button type="button" onClick={onToggle} aria-label={collapsed ? `Show the screens of ${area.label}` : `Fold ${area.label}`} aria-expanded={!collapsed}
        className="absolute -right-3 top-1/2 flex size-6 -translate-y-1/2 items-center justify-center rounded-full border border-line-strong bg-surface text-muted hover:text-fg">
        {collapsed ? <Plus className="size-3.5" aria-hidden="true" /> : <Minus className="size-3.5" aria-hidden="true" />}
      </button>
    </div>
  );
}

function ScreenNode({ s, ghosts, open, selected, onClick, onToggle }) {
  const unvisited = s.state === 'unvisited';
  return (
    <div className="relative h-full">
      <button type="button" onClick={onClick} aria-pressed={selected}
        className={cn(NODE, unvisited ? 'gap-1 px-3 py-2.5' : 'gap-1.5 px-3.5 py-3', nodeBorder(selected, unvisited))}>
        <span className="flex items-center gap-2">
          <MonitorSmartphone className={cn('size-3.5 shrink-0', unvisited ? 'text-faint' : 'text-muted')} aria-hidden="true" />
          <span className={cn('min-w-0 flex-1 truncate font-mono text-[12.5px] font-semibold', unvisited ? 'text-fg-2' : 'text-fg')} title={s.path}>{s.path}</span>
          {!unvisited && <Pct pct={s.pct} className="text-[14px]" />}
        </span>
        <span className="truncate text-xs text-muted">{unvisited ? `${screenName(s)}, not opened by a test` : screenName(s)}</span>
        {!unvisited && (
          <>
            <Bar pct={s.pct} className="mt-1" />
            <span className="mt-auto flex items-center gap-3 text-xs text-muted">
              <span className="inline-flex items-center gap-1" title="Tests that reach this screen"><Route className="size-3" aria-hidden="true" />{plural(s.tests.length, 'test')}</span>
              {s.checked.length > 0
                ? <span className="inline-flex items-center gap-1" title="Checks judged on this screen"><ListChecks className="size-3" aria-hidden="true" />{plural(s.checked.length, 'check')}</span>
                : <span className="font-medium text-warning-text">Nothing checked</span>}
              {s.bugs.length > 0 && <span className="inline-flex items-center gap-1 text-danger-text" title="Bugs filed from checks on this screen"><Bug className="size-3" aria-hidden="true" />{s.bugs.length}</span>}
            </span>
          </>
        )}
      </button>
      {ghosts > 0 && (
        <button type="button" onClick={onToggle} aria-expanded={open}
          aria-label={open ? `Hide the ${plural(ghosts, 'screen')} no test opened` : `Show the ${plural(ghosts, 'screen')} this links to that no test opened`}
          title={`${plural(ghosts, 'linked screen')} no test opened`}
          className="absolute -right-3 top-1/2 flex h-6 min-w-6 -translate-y-1/2 items-center justify-center gap-0.5 rounded-full border border-line-strong bg-surface px-1.5 text-[11px] font-semibold text-fg-2 hover:text-fg">
          {ghosts}<ChevronRight className={cn('size-3 transition-transform duration-150', open && 'rotate-180')} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- the panel

function scopeOf(data, byPath, selected) {
  if (selected.kind === 'screen') return [byPath[selected.path]].filter(Boolean);
  if (selected.kind === 'area') return data.screens.filter((s) => s.area === selected.id || (s.state === 'unvisited' && byPath[s.parent]?.area === selected.id));
  return data.screens;
}

export function Inspector({ data, byPath, selected, onSelect, tab, setTab, picked, setPicked, project, site, onOpenSuite, days, problems, onOpenScreen, onProblemsChanged, bare }) {
  const screens = scopeOf(data, byPath, selected);
  const paths = new Set(screens.map((s) => s.path));
  const gaps = data.gaps.filter((g) => paths.has(g.path) || (selected.kind === 'app' && g.path === '*'));
  const here = (problems || []).filter((p) => paths.has(p.path));
  const testIds = [...new Set(screens.flatMap((s) => s.tests))];
  const [mode, setMode] = useState(null);           // null, 'cover', 'task'
  const coverScreen = (path) => {
    const ids = data.gaps.filter((g) => g.path === path).map((g) => g.id);
    if (!ids.length) return;
    setPicked((p) => new Set([...p, ...ids]));
    setTab('gaps');
    setMode('cover');
  };
  const scroller = useRef(null);
  const selKey = selected.kind === 'screen' ? selected.path : selected.kind === 'area' ? `a:${selected.id}` : 'app';
  useEffect(() => { if (scroller.current) scroller.current.scrollTop = 0; }, [selKey]);
  const trigger = 'inline-flex shrink-0 items-center gap-1.5 border-0 border-b-2 border-solid border-transparent bg-transparent px-0.5 pb-2.5 pt-3 text-[13px] font-medium text-muted transition-colors hover:text-fg data-[state=active]:border-accent data-[state=active]:font-semibold data-[state=active]:text-fg focus-visible:rounded-md';
  const tabs = (
      <Tabs.Root value={tab} onValueChange={setTab} className="flex min-h-0 flex-1 flex-col">
        <Tabs.List aria-label="Details" className="flex shrink-0 gap-2.5 overflow-x-auto border-0 border-b border-solid border-line px-3">
          <Tabs.Trigger value="overview" className={trigger}>Overview</Tabs.Trigger>
          {problems && <Tabs.Trigger value="problems" className={trigger}>Problems<span className={cn('rounded-full px-1.5 text-[11px] font-semibold tabular-nums', here.some((p) => p.severity === 'high') ? 'bg-danger-soft text-danger-text' : 'bg-muted-bg text-fg-2')}>{here.length}</span></Tabs.Trigger>}
          <Tabs.Trigger value="gaps" className={trigger}>Gaps<span className="rounded-full bg-muted-bg px-1.5 text-[11px] font-semibold tabular-nums text-fg-2">{gaps.length}</span></Tabs.Trigger>
          <Tabs.Trigger value="tests" className={trigger}>Tests<span className="rounded-full bg-muted-bg px-1.5 text-[11px] font-semibold tabular-nums text-fg-2">{testIds.length}</span></Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content ref={scroller} value="overview" className="min-h-0 flex-1 overflow-y-auto outline-none">
          {selected.kind === 'screen' && byPath[selected.path]
            ? <ScreenOverview s={byPath[selected.path]} data={data} site={site} onSelect={onSelect} onCover={() => coverScreen(selected.path)}
              gapCount={gaps.length} onOpenScreen={onOpenScreen} problemCount={here.length} onProblems={() => setTab('problems')} />
            : <ScopeOverview data={data} selected={selected} screens={screens} gaps={gaps} onSelect={onSelect} onGaps={() => setTab('gaps')} />}
        </Tabs.Content>
        {problems && (
          <Tabs.Content value="problems" className="min-h-0 flex-1 overflow-y-auto p-2.5 outline-none">
            <ProblemList problems={here} site={site} project={project} showScreen={selected.kind !== 'screen'}
              onSelectScreen={(path) => onSelect({ kind: 'screen', path })} onChange={() => onProblemsChanged?.()}
              empty={<p className="m-0 px-4 py-10 text-center text-[13px] leading-5 text-muted">{selected.kind === 'screen' ? 'No open problems on this screen.' : 'No open problems. Explore the app and explorers report what they run into here.'}</p>} />
          </Tabs.Content>
        )}
        <Tabs.Content value="gaps" className="flex min-h-0 flex-1 flex-col outline-none">
          <Gaps data={data} gaps={gaps} selected={selected} onSelect={onSelect} picked={picked} setPicked={setPicked}
            project={project} site={site} onOpenSuite={onOpenSuite} days={days} mode={mode} setMode={setMode} />
        </Tabs.Content>
        <Tabs.Content value="tests" className="min-h-0 flex-1 overflow-y-auto outline-none">
          <TestList data={data} ids={testIds} screen={selected.kind === 'screen' ? byPath[selected.path] : null} site={site} onOpenSuite={onOpenSuite} />
        </Tabs.Content>
      </Tabs.Root>
  );
  if (bare) return tabs;
  return (
    <Card className="flex min-w-0 flex-col overflow-hidden p-0 @4xl:sticky @4xl:top-4 @4xl:h-[clamp(445px,calc(100vh-289px),641px)]">
      {tabs}
    </Card>
  );
}

function Row({ label, children }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5 text-[13px]">
      <dt className="text-muted">{label}</dt>
      <dd className="m-0 min-w-0 text-right font-medium text-fg">{children}</dd>
    </div>
  );
}

function ScopeOverview({ data, selected, screens, gaps, onSelect, onGaps }) {
  const area = selected.kind === 'area' ? data.areas.find((a) => a.id === selected.id) : null;
  const visited = screens.filter((s) => s.state === 'visited');
  const done = visited.reduce((a, s) => a + s.done, 0);
  const need = visited.reduce((a, s) => a + s.need, 0);
  const pct = area ? area.pct : data.summary.pct;
  const weakest = [...visited].sort((a, b) => (a.pct ?? 101) - (b.pct ?? 101)).slice(0, 5);
  return (
    <div className="flex flex-col gap-4 p-4">
      <div className="flex flex-col gap-2">
        <span className="flex items-center gap-2 text-[15px] font-semibold">
          {area ? <Folder className="size-4 text-muted" aria-hidden="true" /> : data.appInfo.host === 'web' ? <AppWindow className="size-4 text-muted" aria-hidden="true" /> : <HostLogo host={data.appInfo.host} className="size-4" />}
          {area ? area.label : data.appInfo.label}
        </span>
        <div className="flex items-baseline justify-between gap-2">
          <span className="text-[13px] text-muted">Interactions tested{area ? '' : ', up to'}</span>
          <Pct pct={pct} className="text-[22px]" />
        </div>
        <Bar pct={pct} />
        <span className="text-xs text-muted">{done} of {need} ways to use the controls on {plural(visited.length, 'reached screen')}</span>
      </div>
      <dl className="m-0 divide-y divide-line border-0 border-y border-solid border-line">
        {!area && <Row label="Code">{data.appInfo.repo || data.appInfo.label}</Row>}
        <Row label="Screens reached">{visited.length} of {screens.length}</Row>
        <Row label="Gaps">{gaps.length}{gaps.some((g) => g.high) ? <span className="font-normal text-danger-text">, {gaps.filter((g) => g.high).length} first</span> : ''}</Row>
        {!area && <Row label="Runs read">{data.summary.runs} in {data.period.days} days</Row>}
        {!area && data.summary.lastRunAt && <Row label="Latest run">{ago(data.summary.lastRunAt)}</Row>}
      </dl>
      {weakest.length > 0 && (
        <div className="flex flex-col gap-1">
          <h4 className="m-0 text-xs font-semibold uppercase tracking-[0.04em] text-muted">Weakest screens</h4>
          {weakest.map((s) => (
            <button key={s.path} type="button" onClick={() => onSelect({ kind: 'screen', path: s.path })}
              className="flex items-center gap-2.5 rounded-lg border-0 bg-transparent px-1.5 py-1.5 text-left hover:bg-muted-bg">
              <span className="min-w-0 flex-1">
                <span className="block truncate font-mono text-[12.5px] font-semibold text-fg">{s.path}</span>
                <span className="block truncate text-xs text-muted">{screenName(s)}</span>
              </span>
              <span className="w-16 shrink-0"><Bar pct={s.pct} /></span>
              <Pct pct={s.pct} className="w-9 shrink-0 text-right text-[13px]" />
            </button>
          ))}
        </div>
      )}
      {gaps.length > 0 && <Button variant="secondary" size="sm" className="self-start" onClick={onGaps}>See the gaps, weakest first<ChevronRight aria-hidden="true" /></Button>}
      {!area && data.shared?.length > 0 && <ControlList controls={data.shared} data={data} heading="On every screen" />}
      <p className="m-0 flex gap-2 text-xs leading-[18px] text-muted"><Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />{RULES}</p>
    </div>
  );
}

// A screen's controls (or the app's shared ones) grouped by state, each opening to what the
// tests did with it, what is missing, and which tests used it.
function ControlList({ controls, data, heading }) {
  const [open, setOpen] = useState(null);
  const groups = ['none', 'partial', 'covered', 'not_measured'].map((st) => ({ st, items: controls.filter((c) => c.state === st) })).filter((g) => g.items.length);
  return groups.map((g) => (
    <div key={g.st} className="flex flex-col">
      <h4 className="m-0 mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.04em] text-muted">{heading ? `${heading}: ` : ''}{STATE_WORD[g.st]}<span className="font-normal normal-case tracking-normal">{g.items.length}</span></h4>
      <ul className="m-0 flex list-none flex-col p-0">
        {g.items.map((c) => (
          <li key={c.key}>
            <button type="button" onClick={() => setOpen(open === c.key ? null : c.key)} aria-expanded={open === c.key}
              className="flex w-full items-start gap-2.5 rounded-lg border-0 bg-transparent px-1.5 py-1.5 text-left hover:bg-muted-bg">
              <ControlMark state={c.state} className="mt-0.5" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-fg"><ControlName name={c.name} /></span>
                <span className="line-clamp-2 block text-xs leading-[18px] text-muted">{roleWord(c)}{c.missing.length ? `: ${clause(c.missing)}` : c.state === 'covered' ? `: ${clause(c.did)}` : ''}</span>
              </span>
              {c.state !== 'not_measured' && <ChevronDown className={cn('mt-0.5 size-3.5 shrink-0 text-faint transition-transform duration-150', open === c.key && 'rotate-180')} aria-hidden="true" />}
            </button>
            {open === c.key && c.state !== 'not_measured' && <ControlDetail c={c} data={data} />}
          </li>
        ))}
      </ul>
    </div>
  ));
}

// The screen's latest picture, which opens the screen over the map.
function Preview({ s, onOpen, problemCount, onProblems }) {
  return (
    <div className="flex flex-col gap-2">
      <button type="button" onClick={() => onOpen(s.path)} title="Open the screen: pictures, ways in and out, problems, platforms, design"
        className="group relative block overflow-hidden rounded-[12px] border border-line bg-sunken p-0 text-left hover:border-line-strong">
        {s.capture?.url
          ? <img src={s.capture.url} alt="" className="block max-h-[190px] w-full object-cover object-top" />
          : <span className="flex h-24 items-center justify-center text-xs text-muted">No picture yet</span>}
        <span className="absolute bottom-2 right-2 inline-flex h-7 items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 text-xs font-semibold text-fg shadow-card"><Maximize2 className="size-3" aria-hidden="true" />Open the screen</span>
      </button>
      {problemCount > 0 && (
        <button type="button" onClick={onProblems} className="inline-flex items-center gap-1.5 self-start border-0 bg-transparent p-0 text-[13px] font-semibold text-danger-text hover:underline">
          <AlertTriangle className="size-3.5" aria-hidden="true" />{plural(problemCount, 'open problem')} found here
        </button>
      )}
    </div>
  );
}

function ScreenOverview({ s, data, site, onSelect, onCover, gapCount, onOpenScreen, problemCount, onProblems }) {
  const siteBase = (site || '').replace(/\/$/, '');
  if (s.state === 'unvisited') {
    return (
      <div className="flex flex-col gap-4 p-4">
        <ScreenHead s={s} />
        {onOpenScreen && <Preview s={s} onOpen={onOpenScreen} problemCount={problemCount} onProblems={onProblems} />}
        <Message tone="warning" title="No test opened this screen">
          {s.linkedFrom?.length ? 'Tested screens link to it, but no run in this period went there.' : s.foundBy === 'explore' ? 'Explorers found it, but no test goes there.' : 'Tests went there before, but not in this period.'}
        </Message>
        <dl className="m-0 divide-y divide-line border-0 border-y border-solid border-line">
          {s.known && <Row label="Controls known">{s.controlCount || 0}</Row>}
          {s.lastVisitedAt && <Row label="Last tested">{ago(s.lastVisitedAt)}</Row>}
        </dl>
        {s.linkedFrom?.length > 0 && (
          <div className="flex flex-col gap-1">
            <h4 className="m-0 text-xs font-semibold uppercase tracking-[0.04em] text-muted">Linked from</h4>
            {s.linkedFrom.map((p) => (
              <button key={p} type="button" onClick={() => onSelect({ kind: 'screen', path: p })} className="flex items-center gap-2 rounded-lg border-0 bg-transparent px-1.5 py-1 text-left font-mono text-[12.5px] text-link hover:bg-muted-bg">{p}</button>
            ))}
          </div>
        )}
        <Button variant="primary" size="sm" className="self-start" onClick={onCover}><Sparkles aria-hidden="true" />Cover it with TestNinja</Button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-4 p-4">
      <ScreenHead s={s} />
      {onOpenScreen && <Preview s={s} onOpen={onOpenScreen} problemCount={problemCount} onProblems={onProblems} />}
      <div className="flex flex-col gap-2">
        <div className="flex items-baseline justify-between gap-2">
          <span className="text-[13px] text-muted">Interactions tested</span>
          <Pct pct={s.pct} className="text-[22px]" />
        </div>
        <Bar pct={s.pct} />
        <span className="text-xs text-muted">{s.done} of {s.need} ways to use its controls</span>
      </div>
      {gapCount > 0 && (
        <Button variant="secondary" size="sm" className="self-start" onClick={onCover}><Sparkles aria-hidden="true" />{gapCount === 1 ? 'Cover this gap with TestNinja' : `Cover its ${gapCount} gaps with TestNinja`}</Button>
      )}
      <dl className="m-0 divide-y divide-line border-0 border-y border-solid border-line">
        <Row label="Reached by">{plural(s.tests.length, 'test')} in {plural(s.runs, 'run')}</Row>
        <Row label="Checks judged here">{s.checked.length ? s.checked.length : <span className="text-warning-text">None yet</span>}</Row>
        {s.lastVisitedAt && <Row label="Last tested">{ago(s.lastVisitedAt)}</Row>}
        {s.browsers?.length > 0 && (
          <Row label="Browsers"><span className="inline-flex flex-wrap items-center justify-end gap-x-2.5 gap-y-1">{s.browsers.map((b) => { const L = BROWSER[b]; return <span key={b} className="inline-flex items-center gap-1">{L && <L className="size-3.5" />}{BROWSER_NAME[b] || b}</span>; })}</span></Row>
        )}
        {s.bugs.length > 0 && (
          <Row label="Bugs filed here">
            <span className="inline-flex flex-wrap justify-end gap-x-2">{s.bugs.map((k) => <a key={k} href={`${siteBase}/browse/${k}`} onClick={(e) => openLink(e, `${siteBase}/browse/${k}`)} className="text-link hover:underline">{k}</a>)}</span>
          </Row>
        )}
        {s.changes > 0 && <Row label="Changed by"><span className="inline-flex items-center gap-1"><GitPullRequest className="size-3.5 text-muted" aria-hidden="true" />{plural(s.changes, 'pull request')}</span></Row>}
      </dl>
      <ControlList controls={s.controls} data={data} />
      {s.shared > 0 && <p className="m-0 text-xs leading-[18px] text-muted">Plus {plural(s.shared, 'control')} on every screen (the header, navigation or footer), counted once for the app.</p>}
    </div>
  );
}

function ScreenHead({ s }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate font-mono text-[14px] font-semibold text-fg" title={s.path}>{s.path}</span>
        {s.url && <Button variant="subtle" size="icon-sm" onClick={(e) => openLink(e, s.url)} aria-label="Open this screen in the app" title="Open in the app"><ExternalLink /></Button>}
      </span>
      <span className="text-[13px] text-muted">{screenName(s)}</span>
    </div>
  );
}

function ControlDetail({ c, data }) {
  return (
    <div className="mb-1.5 ml-[30px] flex flex-col gap-2 rounded-[10px] border border-line px-3 py-2.5 text-xs">
      <ul className="m-0 flex list-none flex-col gap-1 p-0">
        {c.did.map((d) => <li key={d} className="flex items-center gap-1.5 text-fg-2"><Check className="size-3.5 text-success-text" aria-hidden="true" />{d}</li>)}
        {c.missing.map((m) => <li key={m} className="flex items-center gap-1.5 text-fg-2"><CircleDashed className="size-3.5 text-danger-text" aria-hidden="true" />{m}</li>)}
      </ul>
      {c.usedBy.length > 0 && (
        <div className="flex flex-col gap-0.5">
          <span className="text-muted">Used by</span>
          {c.usedBy.slice(0, 4).map((id) => <span key={id} className="line-clamp-2 text-fg-2">{testName(data.tests[id])}</span>)}
          {c.usedBy.length > 4 && <span className="text-muted">and {c.usedBy.length - 4} more</span>}
        </div>
      )}
    </div>
  );
}

const testName = (t) => (!t ? 'A test' : t.kind === 'suite' ? `${t.suite}: ${t.title}` : `${t.key}: ${t.title}`);

// ---------------------------------------------------------------- gaps and what to do about them

function Gaps({ data, gaps, selected, onSelect, picked, setPicked, project, site, onOpenSuite, days, mode, setMode }) {
  const [done, setDone] = useState(null);
  const shown = gaps.slice(0, 80);
  const pickedHere = shown.filter((g) => picked.has(g.id));
  const toggle = (id) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const allOn = shown.length > 0 && pickedHere.length === shown.length;
  const firsts = shown.filter((g) => g.high).slice(0, 10);
  const ids = [...picked].filter((id) => data.gaps.some((g) => g.id === id));
  return (
    <>
      <div className="flex shrink-0 items-center justify-between gap-2 px-4 pb-1 pt-3">
        <span className="text-xs font-semibold uppercase tracking-[0.04em] text-muted">{selected.kind === 'app' ? 'Weakest first' : `Weakest first, in ${selected.kind === 'area' ? 'this area' : 'this screen'}`}</span>
        {shown.length > 0 && (
          <span className="flex items-center gap-2">
            {firsts.some((g) => !picked.has(g.id)) && !allOn && <Button variant="link" size="sm" onClick={() => setPicked(new Set([...picked, ...firsts.map((g) => g.id)]))}>Pick the first {firsts.length}</Button>}
            <Button variant="link" size="sm" onClick={() => setPicked((p) => { const n = new Set(p); shown.forEach((g) => (allOn ? n.delete(g.id) : n.add(g.id))); return n; })}>{allOn ? 'Clear' : 'Pick all'}</Button>
          </span>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
        {shown.length === 0 && <p className="m-0 px-2 py-8 text-center text-[13px] text-muted">No gaps here: every control on {selected.kind === 'screen' ? 'this screen' : 'these screens'} was used every way it can be.</p>}
        <ul className="m-0 flex list-none flex-col p-0">
          {shown.map((g) => (
            <li key={g.id} className="group flex items-start gap-2.5 rounded-lg px-2 py-2 hover:bg-muted-bg">
              <input type="checkbox" checked={picked.has(g.id)} onChange={() => toggle(g.id)} aria-label={`Pick ${g.name.replace(/ …$/, '')}`}
                className="mt-0.5 size-4 shrink-0 cursor-pointer accent-[var(--tn-accent)]" />
              <button type="button" onClick={() => onSelect(g.path === '*' ? { kind: 'app' } : { kind: 'screen', path: g.path })} className="flex min-w-0 flex-1 items-start gap-2 border-0 bg-transparent p-0 text-left">
                {g.type === 'screen' ? <MonitorSmartphone className="mt-0.5 size-4 shrink-0 text-faint" aria-hidden="true" /> : <ControlMark state={g.state} className="mt-0.5" />}
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline gap-2">
                    <span className={cn('min-w-0 truncate text-[13px] font-medium text-fg', g.type === 'screen' && 'font-mono text-[12.5px]')}>{g.type === 'screen' ? g.path : <ControlName name={g.name} />}</span>
                    {g.high && <span className="shrink-0 text-[11px] font-semibold text-danger-text">Cover first</span>}
                  </span>
                  <span className="block text-xs leading-[18px] text-muted">
                    {g.type === 'screen'
                      ? `${screenName({ title: g.name !== g.path ? g.name : null, path: g.path })}, no test opened it`
                      : <>{ROLE[g.role] || 'Control'}{g.path === '*' ? ' on every screen' : selected.kind !== 'screen' ? <> on <span className="font-mono">{g.path}</span></> : ''}: {clause(g.missing)}</>}
                  </span>
                  {g.reasons.filter((r) => r !== 'On every screen').length > 0 && <span className="block text-xs leading-[18px] text-faint">{g.reasons.filter((r) => r !== 'On every screen').join(', ')}</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <div className="shrink-0 border-0 border-t border-solid border-line p-3">
        {done ? (
          <div className="flex flex-col gap-2" role="status">
            <span className="flex items-center gap-2 text-sm font-semibold text-fg"><StatusMark tone="success" size={16} />{done.title}</span>
            <p className="m-0 text-[13px] leading-5 text-fg-2">{done.text}</p>
            <span className="flex flex-wrap gap-2">
              {done.suiteId && <Button variant="primary" size="sm" onClick={() => onOpenSuite?.(done.suiteId)}>Open the suite<ChevronRight aria-hidden="true" /></Button>}
              {done.url && <Button variant="primary" size="sm" onClick={(e) => openLink(e, done.url)}>Open {done.key}<ExternalLink aria-hidden="true" /></Button>}
              <Button variant="subtle" size="sm" onClick={() => setDone(null)}>Done</Button>
            </span>
          </div>
        ) : mode === 'cover' ? (
          <CoverForm data={data} ids={ids} project={project} days={days} onCancel={() => setMode(null)}
            onDone={(r) => { setMode(null); setPicked(new Set()); setDone(r); }} />
        ) : mode === 'task' ? (
          <TaskForm data={data} ids={ids} project={project} days={days} site={site} onCancel={() => setMode(null)}
            onDone={(r) => { setMode(null); setDone(r); }} />
        ) : (
          <div className="flex flex-col gap-2">
            <Button variant="primary" disabled={!ids.length} onClick={() => setMode('cover')}><Sparkles aria-hidden="true" />{ids.length ? `Cover ${plural(ids.length, 'gap')} with TestNinja` : 'Pick gaps to cover'}</Button>
            <Button variant="subtle" size="sm" disabled={!ids.length} onClick={() => setMode('task')}><SquareCheck aria-hidden="true" />Create a Jira work item for them</Button>
          </div>
        )}
      </div>
    </>
  );
}

function CoverForm({ data, ids, project, days, onCancel, onDone }) {
  const [suites, setSuites] = useState(null);
  const [target, setTarget] = useState('new');
  const [name, setName] = useState(`${data.appInfo.label}: coverage gaps`);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { listSuites(project || undefined).then((r) => setSuites(r.suites || [])).catch(() => setSuites([])); }, [project]);
  const options = [{ value: 'new', label: 'A new suite' }, ...(suites || []).map((s) => ({ value: s.id, label: s.name, hint: plural(s.counts.active, 'test') }))];
  const start = async () => {
    setBusy(true);
    try {
      const r = await coverGaps({ app: data.app, days, project: project || null, gaps: ids, suiteId: target === 'new' ? null : target, suiteName: target === 'new' ? name.trim() : null, projectKey: project || null });
      const suite = target === 'new' ? name.trim() : suites.find((s) => s.id === target)?.name;
      onDone({ suiteId: r.suiteId, title: `Exploring for ${plural(r.gaps, 'gap')}`, text: `TestNinja is using the app now. The tests it proposes arrive in “${suite}” for you to keep or drop.` });
    } catch (e) { setError(e.message); setBusy(false); }
  };
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-[13px] leading-5 text-fg-2">TestNinja opens the app, works out {ids.length === 1 ? 'a test for this gap, and proposes it' : `a test for each of the ${ids.length} gaps, and proposes them`} in a suite. Nothing counts until someone keeps it.</p>
      <Field label="Put the tests in">
        {suites === null ? <Skeleton className="h-9" /> : <Select value={target} onValueChange={setTarget} options={options} aria-label="Suite" />}
      </Field>
      {target === 'new' && <Field label="Suite name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>}
      {error && <Message tone="danger" onClose={() => setError(null)}>{error}</Message>}
      <span className="flex justify-end gap-2">
        <Button variant="subtle" size="sm" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" size="sm" loading={busy} disabled={target === 'new' && !name.trim()} onClick={start}>{!busy && <Sparkles aria-hidden="true" />}Start exploring</Button>
      </span>
    </div>
  );
}

function TaskForm({ data, ids, project, days, onCancel, onDone }) {
  const guess = project || Object.values(data.tests).find((t) => t.key)?.key?.split('-')[0] || '';
  const [key, setKey] = useState(guess);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const create = async () => {
    setBusy(true);
    try {
      const r = await coverageTask({ app: data.app, days, project: project || null, gaps: ids, projectKey: key.trim().toUpperCase() });
      onDone({ key: r.key, url: r.url, title: `Created ${r.key}`, text: `It lists ${ids.length === 1 ? 'the gap' : `the ${ids.length} gaps`} by screen, with a link back to this map.` });
    } catch (e) { setError(e.message); setBusy(false); }
  };
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-[13px] leading-5 text-fg-2">A work item that lists {ids.length === 1 ? 'this gap' : `these ${ids.length} gaps`} by screen, for teams that plan test work in Jira.</p>
      <Field label="Jira project"><Input value={key} onChange={(e) => setKey(e.target.value)} placeholder="KAN" /></Field>
      {error && <Message tone="danger" onClose={() => setError(null)}>{error}</Message>}
      <span className="flex justify-end gap-2">
        <Button variant="subtle" size="sm" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" size="sm" loading={busy} disabled={!key.trim()} onClick={create}>Create the work item</Button>
      </span>
    </div>
  );
}

// ---------------------------------------------------------------- tests

function TestList({ data, ids, screen, site, onOpenSuite }) {
  const siteBase = (site || '').replace(/\/$/, '');
  const tests = ids.map((id) => ({ id, ...data.tests[id] })).filter((t) => t.title)
    .sort((a, b) => (a.kind === b.kind ? (a.key || a.suite || '').localeCompare(b.key || b.suite || '') : a.kind === 'criterion' ? -1 : 1));
  if (!tests.length) return <p className="m-0 px-6 py-10 text-center text-[13px] text-muted">No test reaches {screen ? 'this screen' : 'these screens'} in this period.</p>;
  return (
    <ul className="m-0 flex list-none flex-col p-2">
      {tests.map((t) => {
        const st = STATUS[t.status] || STATUS.pending;
        const open = t.kind === 'criterion' ? (e) => openLink(e, `${siteBase}/browse/${t.key}`) : () => onOpenSuite?.(t.suiteId);
        return (
          <li key={t.id}>
            <button type="button" onClick={open} className="flex w-full items-start gap-2.5 rounded-lg border-0 bg-transparent px-2 py-2 text-left hover:bg-muted-bg">
              <StatusMark tone={st.tone} size={16} className="mt-0.5 shrink-0" label={st.label} />
              <span className="min-w-0 flex-1">
                <span className="line-clamp-2 text-[13px] font-medium leading-[18px] text-fg">{t.title}</span>
                <span className="block text-xs leading-[18px] text-muted">
                  {t.kind === 'criterion' ? `${t.key}, acceptance criterion` : `Suite ${t.suite}${t.group ? `, ${t.group}` : ''}`}
                  {screen?.checked.includes(t.id) && <span className="ml-1.5 font-medium text-success-text">Checked here</span>}
                </span>
              </span>
              <span className="shrink-0 text-xs text-muted">{ago(t.at)}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
