// One screen of the app map, opened over the canvas (backend appmap.screen_detail).
//
// Left: its pictures, per browser or phone, newest first, from explorers and test runs. Right:
//   Overview    how tests cover it, the ways in and out (with the controls people used), when it
//               was first and last seen
//   Problems    what explorers found here, to file as bugs, hand to a coding agent or dismiss
//   Platforms   the screen on iPhone next to Android (or Chrome next to another browser)
//   Design      the Figma frame linked to it, compared with the built screen; link one here
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import * as Tabs from '@radix-ui/react-tabs';
import {
  ArrowDownLeft, ArrowUpRight, ExternalLink, Link2, Loader2, Monitor, RefreshCw, Smartphone, Sparkles, Tablet, Unlink, X,
} from 'lucide-react';
import { checkDesignNow, getScreen, linkDesign, reviewDesign, unlinkDesign } from '../api.js';
import { ago, cn, openLink, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Field, Input, Segmented } from '@/components/ui/controls';
import { FigmaLogo, ScreenLogo } from '@/components/brands';
import { Message, Skeleton } from '@/components/kit';
import { Compare } from '@/components/compare';
import { DesignCheck } from '../panel/Design.jsx';
import { PlatformCheck } from '../panel/Platforms.jsx';
import { ProblemList } from './Problems.jsx';
import { screenName } from './Coverage.jsx';

const DEVICE_WORD = { desktop: 'Desktop', phone: 'Phone size', tablet: 'Tablet', firefox: 'Firefox', edge: 'Edge', safari: 'Safari' };

export function deviceLabel(c) {
  if (c.platform === 'ios') return c.device && c.device !== 'ios' ? c.device : 'iPhone';
  if (c.platform === 'android') return c.device && c.device !== 'android' ? c.device : 'Android';
  return DEVICE_WORD[c.device] || c.device || 'Desktop';
}

export function DeviceIcon({ c, className }) {
  if (c.platform === 'ios' || c.platform === 'android' || ['firefox', 'edge', 'safari'].includes(c.device)) return <ScreenLogo screen={c.platform !== 'web' ? c.platform : c.device} className={className} />;
  const Icon = c.device === 'phone' ? Smartphone : c.device === 'tablet' ? Tablet : Monitor;
  return <Icon className={className} aria-hidden="true" />;
}

export default function ScreenView({ app, path, mapScreen, site, project, onClose, onSelect, onCover, onProblemsChanged }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState('overview');
  const load = useCallback(() => getScreen(app, path).then((r) => { setData(r.screen); setError(null); return r.screen; })
    .catch((e) => setError(e.message)), [app, path]);
  useEffect(() => { setData(null); setTab('overview'); load(); }, [load]);
  useEffect(() => {
    const esc = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onClose]);
  const s = mapScreen || {};
  const openProblems = (data?.problems || []).filter((p) => p.state === 'open').length;
  const trigger = 'inline-flex items-center gap-1.5 border-0 border-b-2 border-solid border-transparent bg-transparent px-1 pb-2.5 pt-3 text-[13px] font-medium text-muted transition-colors hover:text-fg data-[state=active]:border-accent data-[state=active]:font-semibold data-[state=active]:text-fg focus-visible:rounded-md';
  const count = (n) => (n > 0 ? <span className="rounded-full bg-muted-bg px-1.5 text-[11px] font-semibold tabular-nums text-fg-2">{n}</span> : null);
  return (
    <div role="dialog" aria-label={`Screen ${path}`} className="absolute inset-0 z-20 flex flex-col overflow-hidden rounded-[16px] border border-line bg-surface shadow-pop animate-pop-in">
      <div className="flex shrink-0 items-center gap-3 border-0 border-b border-solid border-line px-4 py-3">
        <div className="min-w-0 flex-1">
          <span className="block truncate text-[16px] font-bold leading-6 tracking-[-0.01em] text-fg">{screenName({ title: data?.title || s.title, path })}</span>
          <span className="flex flex-wrap items-center gap-x-3 text-xs text-muted">
            <span className="font-mono">{path}</span>
            {data && <span>{data.captures.length ? `${plural(data.captures.length, 'picture')}` : 'No picture yet'}</span>}
            {data?.explorations > 0 && <span>Explored {data.explorations === 1 ? 'once' : `${data.explorations} times`}</span>}
          </span>
        </div>
        {(data?.url || s.url) && <Button size="sm" onClick={(e) => openLink(e, data?.url || s.url)}>Open in the app<ExternalLink aria-hidden="true" /></Button>}
        <Button variant="subtle" size="icon-sm" onClick={onClose} aria-label="Close the screen"><X /></Button>
      </div>
      {error && !data ? <div className="p-4"><Message tone="danger" title="The screen could not load">{error}</Message></div> : !data ? (
        <div className="grid min-h-0 flex-1 gap-4 p-4 @3xl:grid-cols-2"><Skeleton className="h-full min-h-[240px]" /><Skeleton className="h-full min-h-[240px]" /></div>
      ) : (
        <div className="grid min-h-0 flex-1 @3xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
          <Pictures captures={data.captures} />
          <Tabs.Root value={tab} onValueChange={setTab} className="flex min-h-0 flex-col border-0 border-t border-solid border-line @3xl:border-l @3xl:border-t-0">
            <Tabs.List aria-label="About this screen" className="flex shrink-0 gap-4 overflow-x-auto border-0 border-b border-solid border-line px-4">
              <Tabs.Trigger value="overview" className={trigger}>Overview</Tabs.Trigger>
              <Tabs.Trigger value="problems" className={trigger}>Problems{count(openProblems)}</Tabs.Trigger>
              <Tabs.Trigger value="platforms" className={trigger}>Platforms{data.compares.length > 0 && count(data.compares[0].counts.real)}</Tabs.Trigger>
              <Tabs.Trigger value="design" className={trigger}><FigmaLogo className="size-3.5" />Design</Tabs.Trigger>
            </Tabs.List>
            <Tabs.Content value="overview" className="min-h-0 flex-1 overflow-y-auto outline-none">
              <Overview data={data} s={s} onSelect={onSelect} onCover={onCover} />
            </Tabs.Content>
            <Tabs.Content value="problems" className="min-h-0 flex-1 overflow-y-auto p-3 outline-none">
              <ProblemList problems={data.problems} site={site} project={project}
                onChange={(p) => { setData((d) => ({ ...d, problems: d.problems.map((x) => (x.id === p.id ? p : x)) })); onProblemsChanged?.(); }}
                empty={<p className="m-0 px-4 py-10 text-center text-[13px] text-muted">No explorer found a problem on this screen.</p>} />
            </Tabs.Content>
            <Tabs.Content value="platforms" className="min-h-0 flex-1 overflow-y-auto p-3 outline-none">
              <PlatformsTab data={data} onUpdate={(c) => setData((d) => ({ ...d, compares: d.compares.map((x) => (x.id === c.id ? c : x)) }))} />
            </Tabs.Content>
            <Tabs.Content value="design" className="min-h-0 flex-1 overflow-y-auto p-3 outline-none">
              <DesignTab app={app} path={path} data={data} reload={load} setData={setData} />
            </Tabs.Content>
          </Tabs.Root>
        </div>
      )}
    </div>
  );
}

// The screen's pictures: one device at a time, the newest first, the others in a strip.
function Pictures({ captures }) {
  const groups = useMemo(() => {
    const out = [];
    for (const c of captures) {
      const key = `${c.platform}|${c.device}`;
      let g = out.find((x) => x.key === key);
      if (!g) { g = { key, items: [], c }; out.push(g); }
      g.items.push(c);
    }
    return out;
  }, [captures]);
  const [group, setGroup] = useState(groups[0]?.key);
  const [index, setIndex] = useState(0);
  useEffect(() => { setGroup(groups[0]?.key); setIndex(0); }, [groups]);
  const g = groups.find((x) => x.key === group) || groups[0];
  if (!g) {
    return (
      <div className="flex min-h-[220px] flex-col items-center justify-center gap-2 bg-sunken p-6 text-center">
        <Monitor className="size-7 text-faint" aria-hidden="true" />
        <p className="m-0 max-w-[260px] text-[13px] leading-5 text-muted">No picture of this screen yet. Explorers take one when they reach it, and test runs when they judge a check here.</p>
      </div>
    );
  }
  const cur = g.items[Math.min(index, g.items.length - 1)];
  const tall = cur.height / cur.width > 1.4;
  return (
    <div className="flex min-h-0 flex-col gap-2.5 bg-sunken p-3">
      {groups.length > 1 && (
        <Segmented size="sm" label="Device" value={g.key} onChange={(v) => { setGroup(v); setIndex(0); }}
          options={groups.map((x) => ({ value: x.key, label: deviceLabel(x.c), icon: <DeviceIcon c={x.c} /> }))} />
      )}
      <a href={cur.url} onClick={(e) => openLink(e, cur.url)} title="Open the picture full size"
        className={cn('relative flex justify-center overflow-hidden rounded-[12px]', tall ? 'min-h-[200px] flex-1 items-start' : 'items-start border border-line bg-surface')}>
        <img src={cur.url} alt={`${deviceLabel(cur)} picture of the screen`} className={cn('block max-h-full', tall ? 'h-full w-auto rounded-[22px] border border-line object-contain shadow-card' : 'h-auto w-full object-contain object-top')} />
      </a>
      <div className="flex items-center gap-2 text-xs text-muted">
        <span className="tabular-nums">{Math.min(index, g.items.length - 1) + 1} / {g.items.length}</span>
        <span>{cur.source === 'explore' ? 'Explorer' : 'Test run'}, {ago(cur.at)}</span>
      </div>
      {g.items.length > 1 && (
        <div className="flex gap-1.5 overflow-x-auto pb-0.5">
          {g.items.map((c, i) => (
            <button key={c.id} type="button" onClick={() => setIndex(i)} aria-label={`Picture ${i + 1}`} aria-pressed={i === index}
              className={cn('shrink-0 overflow-hidden rounded-md border-2 bg-surface p-0', i === index ? 'border-accent' : 'border-transparent hover:border-line-strong')}>
              <img src={c.url} alt="" className={cn('block object-cover object-top', tall ? 'h-16 w-8' : 'h-10 w-16')} loading="lazy" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Moves({ title, icon, moves, onSelect, empty }) {
  return (
    <div className="flex flex-col gap-1">
      <h4 className="m-0 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.04em] text-muted">{icon}{title}<span className="font-normal normal-case tracking-normal">{moves.length}</span></h4>
      {!moves.length ? <p className="m-0 text-xs text-muted">{empty}</p> : (
        <ul className="m-0 flex list-none flex-col p-0">
          {moves.map((m) => (
            <li key={m.path}>
              <button type="button" onClick={() => onSelect(m.path)} className="flex w-full items-center gap-2.5 rounded-lg border-0 bg-transparent px-1.5 py-1.5 text-left hover:bg-muted-bg">
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[13px] font-medium text-fg">{screenName(m)}</span>
                  <span className="block truncate text-xs text-muted"><span className="font-mono">{m.path}</span>{m.via.length > 0 && <> · via {m.via.map((v) => `“${v}”`).join(', ')}</>}</span>
                </span>
                <span className="shrink-0 text-right text-[11px] leading-4 text-muted">{m.tests > 0 && <span className="block">{plural(m.tests, 'test')}</span>}{m.explores > 0 && <span className="block">{plural(m.explores, 'explorer')}</span>}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Overview({ data, s, onSelect, onCover }) {
  const tested = s.state === 'visited';
  const gaps = (s.counts?.none || 0) + (s.counts?.partial || 0);
  return (
    <div className="flex flex-col gap-4 p-4">
      {tested ? (
        <div className="flex flex-col gap-1.5">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-[13px] text-muted">Interactions tested</span>
            <span className={cn('text-[22px] font-bold tabular-nums', s.pct == null ? 'text-muted' : s.pct < 50 ? 'text-danger-text' : s.pct < 80 ? 'text-warning-text' : 'text-success-text')}>{s.pct == null ? '–' : `${s.pct}%`}</span>
          </div>
          <span className="block h-1 w-full overflow-hidden rounded-full bg-muted-bg"><span className="block h-full rounded-full" style={{ width: `${s.pct || 0}%`, background: s.pct < 50 ? 'var(--tn-danger)' : s.pct < 80 ? 'var(--tn-warning)' : 'var(--tn-success)' }} /></span>
          <span className="text-xs text-muted">{plural(s.tests?.length || 0, 'test')} reach it, {plural(s.checked?.length || 0, 'check')} judged here</span>
          {gaps > 0 && <Button size="sm" variant="secondary" className="mt-1 self-start" onClick={() => onCover(data.path)}><Sparkles aria-hidden="true" />Cover its {plural(gaps, 'gap')} with TestNinja</Button>}
        </div>
      ) : (
        <Message tone="warning" title="No test opens this screen" action={<Button size="sm" variant="primary" onClick={() => onCover(data.path)}><Sparkles aria-hidden="true" />Cover it</Button>}>
          {data.foundBy === 'explore' ? 'Explorers found it; TestNinja can propose tests that go there.' : 'Tests went there before, but not in this period.'}
        </Message>
      )}
      <Moves title="Ways in" icon={<ArrowDownLeft className="size-3.5" aria-hidden="true" />} moves={data.movesIn} onSelect={onSelect} empty="Nobody has come here from another screen yet." />
      <Moves title="Ways out" icon={<ArrowUpRight className="size-3.5" aria-hidden="true" />} moves={data.movesOut} onSelect={onSelect} empty="Nobody has gone on from here yet." />
      <dl className="m-0 divide-y divide-line border-0 border-y border-solid border-line">
        {[['Found by', data.foundBy === 'explore' ? 'An explorer' : 'A test run'], ['First seen', ago(data.firstSeenAt)], ['Last seen', ago(data.lastSeenAt)],
          ['Platforms', [...new Set(data.captures.map((c) => deviceLabel(c)))].join(', ') || '–']].map(([k, v]) => (
          <div key={k} className="flex items-baseline justify-between gap-3 py-1.5 text-[13px]"><dt className="text-muted">{k}</dt><dd className="m-0 text-right font-medium text-fg">{v}</dd></div>
        ))}
      </dl>
    </div>
  );
}

function PlatformsTab({ data, onUpdate }) {
  if (data.compares.length) {
    return <div className="flex flex-col gap-3">{data.compares.slice(0, 1).map((c) => <PlatformCheck key={c.id} check={c} onUpdate={onUpdate} compact />)}</div>;
  }
  const ios = data.captures.find((c) => c.platform === 'ios');
  const android = data.captures.find((c) => c.platform === 'android');
  if (ios && android) {
    return (
      <div className="flex flex-col gap-3">
        <p className="m-0 text-[13px] leading-5 text-muted">Both phones reached this screen. TestNinja compares them when an exploration runs on both.</p>
        <Compare left={{ src: ios.url, width: ios.width, height: ios.height, label: deviceLabel(ios), icon: <ScreenLogo screen="ios" /> }}
          right={{ src: android.url, width: android.width, height: android.height, label: deviceLabel(android), icon: <ScreenLogo screen="android" /> }} maxHeight={560} />
      </div>
    );
  }
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
      <span className="flex items-center gap-2"><ScreenLogo screen="ios" className="size-5" /><ScreenLogo screen="android" className="size-5" /></span>
      <p className="m-0 max-w-[340px] text-[13px] leading-5 text-muted">Explore the app on both an iPhone and an Android build, or test a work item on both, and TestNinja puts this screen side by side with the differences called out.</p>
    </div>
  );
}

function DesignTab({ app, path, data, reload, setData }) {
  const [url, setUrl] = useState('');
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [checking, setChecking] = useState(false);
  const design = data.design;
  const act = async (what, fn) => {
    setBusy(what);
    try { await fn(); setError(null); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const link = () => act('link', async () => { const r = await linkDesign(app, path, url.trim()); setData((d) => ({ ...d, design: r.design })); setUrl(''); });
  const unlink = () => act('unlink', async () => { await unlinkDesign(app, path); setData((d) => ({ ...d, design: null })); });
  const check = () => act('check', async () => {
    await checkDesignNow(app, path);
    setChecking(true);
    const before = design?.latest?.id;
    for (let i = 0; i < 18; i += 1) {
      // eslint-disable-next-line no-await-in-loop
      await new Promise((r) => setTimeout(r, 10000));
      // eslint-disable-next-line no-await-in-loop
      const next = await reload();
      if (next?.design?.latest && next.design.latest.id !== before) break;
    }
    setChecking(false);
  });
  const review = async (id, decision, note) => {
    const r = await reviewDesign(id, decision, note);
    const mine = (r.checks || []).find((c) => c.id === id);
    if (mine) setData((d) => ({ ...d, design: { ...d.design, latest: mine } }));
  };
  if (!design?.link) {
    return (
      <div className="flex flex-col gap-3 p-1">
        {design?.latest && <DesignCheck check={design.latest} onReview={review} compact />}
        <div className="flex flex-col gap-3 rounded-[14px] border border-line p-4">
          <span className="flex items-center gap-2 text-[14px] font-semibold text-fg"><FigmaLogo className="size-4" />Link a Figma frame</span>
          <p className="m-0 text-[13px] leading-5 text-muted">Every run and explorer that reaches this screen then compares it with the design: wording, sizes, colours, spacing and what is missing.</p>
          <Field label="Figma link" hint="In Figma, select the frame and use Copy link to selection.">
            <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.figma.com/design/…?node-id=12-34" />
          </Field>
          {error && <Message tone="danger" onClose={() => setError(null)}>{error}</Message>}
          <Button variant="primary" size="sm" className="self-start" loading={busy === 'link'} disabled={!/figma\.com\//.test(url)} onClick={link}>{busy !== 'link' && <Link2 aria-hidden="true" />}Link the frame</Button>
        </div>
      </div>
    );
  }
  const l = design.link;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3 rounded-[14px] border border-line p-3">
        {l.thumbUrl ? <img src={l.thumbUrl} alt="" className="h-12 w-[72px] shrink-0 rounded-md border border-line object-cover object-top" /> : <FigmaLogo className="size-6" />}
        <span className="min-w-[160px] flex-1">
          <span className="block truncate text-[13px] font-semibold text-fg">{l.name || 'Figma frame'}</span>
          <span className="block text-xs text-muted">{l.width && l.height ? `${l.width} × ${l.height}, ` : ''}linked {ago(l.at)}</span>
        </span>
        <span className="flex gap-1.5">
          <Button size="sm" variant="secondary" loading={busy === 'check' || checking} onClick={check}>{!(busy === 'check' || checking) && <RefreshCw aria-hidden="true" />}{checking ? 'Checking' : 'Check now'}</Button>
          <Button size="icon-sm" variant="subtle" onClick={(e) => openLink(e, l.url)} aria-label="Open in Figma" title="Open in Figma"><ExternalLink /></Button>
          <Button size="icon-sm" variant="subtle" loading={busy === 'unlink'} onClick={unlink} aria-label="Unlink the frame" title="Unlink the frame">{busy !== 'unlink' && <Unlink />}</Button>
        </span>
      </div>
      {error && <Message tone="danger" onClose={() => setError(null)}>{error}</Message>}
      {checking && <p className="m-0 flex items-center gap-2 text-[13px] text-muted"><Loader2 className="size-3.5 animate-spin" aria-hidden="true" />TestNinja is opening the screen and comparing it with the frame. This takes about a minute.</p>}
      {design.latest ? <DesignCheck check={design.latest} onReview={review} compact />
        : !checking && <p className="m-0 rounded-[14px] border border-dashed border-line px-4 py-6 text-center text-[13px] text-muted">Not compared yet. It is checked when a run or an explorer reaches this screen, or now with Check now.</p>}
      <p className="m-0 text-xs text-muted">Compared at the frame’s width, {l.width ? `${l.width} px` : 'as designed'}.</p>
    </div>
  );
}
