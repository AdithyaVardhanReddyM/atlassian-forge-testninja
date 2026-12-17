// Sending explorer agents into an app (backend appmap.py, runner mapper.py), in the side panel of
// the app map.
//
//   ExploreForm         where (an address, or Android and iPhone builds), on which screens, how
//                       many explorers, the strategy and time limit, the test account (one per
//                       explorer when wanted), the areas to focus on and what never to touch
//   ExplorationStatus   each explorer while it works: what it is doing now, screens mapped,
//                       problems found, its live view, and stopping it
//
// Each explorer is a run of its own, with its own browser (or pair of phones), live view and
// recording; they share the work through TestNinja, so they spread over the app instead of
// repeating each other.
import React, { useEffect, useMemo, useState } from 'react';
import {
  Check, Compass, Eye, KeyRound, Loader2, Minus, Monitor, Plus, ShieldOff, Smartphone, Square, Tablet, Target, X,
} from 'lucide-react';
import { getMapOptions, listPlaces, startExploration, stopExploration } from '../api.js';
import { PlacePicker } from '@/components/places';
import { ago, cn, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Field, Input, Switch, Textarea } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { AndroidLogo, AppleLogo } from '@/components/brands';
import { Message, Skeleton, StatusMark } from '@/components/kit';

const STRATEGY = [
  { value: 'balanced', label: 'Balanced', hint: 'Every area, a level deep' },
  { value: 'wide', label: 'Wide', hint: 'As many screens as possible' },
  { value: 'deep', label: 'Deep', hint: 'Flows end to end' },
  { value: 'unpredictable', label: 'Unpredictable', hint: 'Back, reload, double clicks, odd input' },
];
const SCREEN_OPTIONS = [
  { value: 'desktop', label: 'Desktop', icon: <Monitor aria-hidden="true" /> },
  { value: 'phone', label: 'Phone', icon: <Smartphone aria-hidden="true" /> },
  { value: 'tablet', label: 'Tablet', icon: <Tablet aria-hidden="true" /> },
  { value: 'android', label: 'Android app', icon: <AndroidLogo /> },
  { value: 'ios', label: 'iPhone app', icon: <AppleLogo /> },
];
const CUSTOM = '__other__';
const APP_SCREENS = ['android', 'ios'];

/** Browser screen sizes and app builds as two rows of the same toggles: either row may be
 * empty, as long as something is picked. */
function ScreenPicker({ value, onChange, apps }) {
  const toggle = (v) => {
    const next = value.includes(v) ? value.filter((x) => x !== v) : [...value, v];
    if (next.length) onChange(SCREEN_OPTIONS.map((o) => o.value).filter((x) => next.includes(x)));
  };
  const group = (label, options) => options.length > 0 && (
    <div className="flex items-center gap-3">
      <span className="w-[52px] shrink-0 text-xs text-muted">{label}</span>
      <div role="group" aria-label={label} className="inline-flex max-w-full gap-0.5 overflow-x-auto rounded-[10px] bg-muted-bg p-[3px]">
        {options.map((o) => {
          const on = value.includes(o.value);
          return (
            <button key={o.value} type="button" aria-pressed={on} onClick={() => toggle(o.value)}
              className={cn('inline-flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border-0 px-2.5 text-xs font-medium transition-colors duration-150 [&_svg]:size-3.5',
                on ? 'bg-surface font-semibold text-fg shadow-[0_1px_2px_rgba(30,31,33,0.14)] dark:bg-line-strong' : 'bg-transparent text-muted hover:text-fg')}>
              {o.icon}{o.label}
            </button>
          );
        })}
      </div>
    </div>
  );
  return (
    <div className="flex flex-col gap-2">
      {group('Browser', SCREEN_OPTIONS.filter((o) => !APP_SCREENS.includes(o.value)))}
      {group('Apps', SCREEN_OPTIONS.filter((o) => apps.includes(o.value)))}
    </div>
  );
}

function Section({ icon, title, hint, children, className }) {
  return (
    <div className={cn('flex flex-col gap-3 rounded-[14px] border border-line p-3.5', className)}>
      <div className="flex items-start gap-2.5">
        <span className="mt-px flex size-7 shrink-0 items-center justify-center rounded-lg border border-line text-muted [&_svg]:size-4">{icon}</span>
        <span className="min-w-0">
          <span className="block text-[13px] font-semibold leading-5 text-fg">{title}</span>
          {hint && <span className="block text-xs leading-[18px] text-muted">{hint}</span>}
        </span>
      </div>
      {children}
    </div>
  );
}

/** `last`: the latest exploration of this app, whose setup the form starts from. */
export function ExploreForm({ app, appLabel, last, onCancel, onLaunched }) {
  const [opts, setOpts] = useState(null);
  const [error, setError] = useState(null);
  const [address, setAddress] = useState('');
  const [custom, setCustom] = useState('');
  const [screens, setScreens] = useState(['desktop']);
  const [builds, setBuilds] = useState({});
  const [explorers, setExplorers] = useState(3);
  const [minutes, setMinutes] = useState('10');
  const [strategy, setStrategy] = useState('balanced');
  const [account, setAccount] = useState('none');
  const [each, setEach] = useState(false);
  const [plan, setPlan] = useState([]);
  const [focus, setFocus] = useState('');
  const [instructions, setInstructions] = useState('');
  const [from, setFrom] = useState([]);
  const [places, setPlaces] = useState([]);
  useEffect(() => { listPlaces().then((r) => setPlaces(r.places)).catch(() => {}); }, []);
  const [avoid, setAvoid] = useState('');
  const [allowChanges, setAllowChanges] = useState(false);
  const [a11y, setA11y] = useState(true);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    getMapOptions(app).then((o) => {
      setOpts(o);
      setAddress(o.addresses[0]?.value || CUSTOM);
      setAccount(o.accounts.find((a) => a.isDefault)?.id || o.accounts[0]?.id || 'none');
      setAvoid(o.defaults.avoid);
      setBuilds({ android: o.builds.android[0]?.id, ios: o.builds.ios[0]?.id });
      if (last) {
        // "Explore again" starts from the last exploration's setup.
        const picked = (last.screens || []).filter((s) => !APP_SCREENS.includes(s) || o.builds[s]?.length);
        if (picked.length) setScreens(picked);
        const webExplorers = (last.explorers || []).filter((x) => !(x.screens || []).some((s) => APP_SCREENS.includes(s))).length;
        if (webExplorers) setExplorers(Math.min(o.maxExplorers || 5, webExplorers));
        if (last.minutes) setMinutes(String(last.minutes));
        if (last.strategy) setStrategy(last.strategy);
        if (last.focus) setFocus(last.focus);
        if (last.address) {
          if (o.addresses.some((a) => a.value === last.address)) setAddress(last.address);
          else { setAddress(CUSTOM); setCustom(last.address); }
        }
      }
    }).catch((e) => setError(e.message));
  }, [app]); // eslint-disable-line react-hooks/exhaustive-deps
  const max = opts?.maxExplorers || 5;
  const phones = screens.filter((s) => s === 'android' || s === 'ios');
  const web = screens.filter((s) => !phones.includes(s));
  const where = address === CUSTOM ? custom.trim() : address;
  const count = web.length ? explorers + (phones.length ? 1 : 0) : Math.min(explorers, 2);
  useEffect(() => {
    setPlan((p) => Array.from({ length: explorers }, (_, i) => p[i] || { focus: '', accountId: '' }));
  }, [explorers]);
  const accountOptions = useMemo(() => [
    ...(opts?.accounts || []).map((a) => ({ value: a.id, label: a.label, hint: a.isDefault ? 'default' : undefined })),
    { value: 'none', label: 'No sign-in' },
  ], [opts]);
  if (error && !opts) return <div className="p-4"><Message tone="danger" title="Explore could not load">{error}</Message></div>;
  if (!opts) return <div className="flex flex-col gap-3 p-4"><Skeleton className="h-8 w-40" /><Skeleton className="h-24" /><Skeleton className="h-40" /><Skeleton className="h-24" /></div>;
  const missing = phones.filter((p) => !builds[p]);
  const ready = (web.length ? /^https?:\/\/\S+\.\S+/.test(where) : true) && phones.every((p) => builds[p]) && screens.length > 0;
  const launch = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await startExploration({
        app: opts.app || app || null, address: web.length ? where : null, screens,
        builds: phones.length ? Object.fromEntries(phones.map((p) => [p, builds[p]])) : null,
        explorers, minutes: Number(minutes), strategy, focus: focus.trim() || null, avoid: avoid.trim() || null,
        instructions: instructions.trim() || null, place: web.length ? from[0] || null : null,
        allowChanges, a11y, accountId: account,
        plan: each ? plan.map((p) => ({ focus: p.focus.trim() || null, accountId: p.accountId || null })) : null,
      });
      onLaunched(res.exploration);
    } catch (e) { setError(e.message); setBusy(false); }
  };
  const buildOptions = (p) => (opts.builds[p] || []).map((b) => ({ value: b.id, label: b.name || 'Build', hint: [b.version, b.commit].filter(Boolean).join(' · ') || ago(b.at) }));
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 items-start gap-3 border-0 border-b border-solid border-line px-4 py-3.5">
        <div className="min-w-0 flex-1">
          <h3 className="m-0 text-[16px] font-bold leading-6 tracking-[-0.01em]">Explore the app</h3>
          <p className="m-0 text-[13px] leading-5 text-muted">Explorer agents map {appLabel || 'the app'} screen by screen and report every problem they run into.</p>
        </div>
        <Button variant="subtle" size="icon-sm" onClick={onCancel} aria-label="Close"><X /></Button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-3.5 overflow-y-auto px-4 py-4">
        <Field label="Screens">
          <ScreenPicker value={screens} onChange={setScreens} apps={APP_SCREENS.filter((p) => opts.builds[p]?.length)} />
        </Field>
        {web.length > 0 && (
          <Field label="Address" hint={address === CUSTOM ? 'Your staging site or a pull request’s preview' : undefined}>
            <Select value={address} onValueChange={setAddress} aria-label="Address"
              options={[...opts.addresses.map((a) => ({ value: a.value, label: a.label, hint: a.hint?.replace(/^https?:\/\//, '') })), { value: CUSTOM, label: 'Another address…' }]} />
          </Field>
        )}
        {web.length > 0 && address === CUSTOM && <Input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="https://staging.example.com" aria-label="Address to explore" autoFocus />}
        {phones.map((p) => (
          <Field key={p} label={p === 'ios' ? 'iPhone build' : 'Android build'}>
            <Select value={builds[p]} onValueChange={(v) => setBuilds((b) => ({ ...b, [p]: v }))} options={buildOptions(p)} aria-label={`${p} build`} />
          </Field>
        ))}
        {(!opts.builds.android?.length && !opts.builds.ios?.length) && (
          <p className="m-0 -mt-1 text-xs leading-[18px] text-muted">To explore the Android or iPhone app, give TestNinja a build first: from your pipeline, or uploaded on a work item.</p>
        )}

        <Section icon={<Compass />} title="Explorers" hint={phones.length && !web.length ? 'On phones each explorer drives both platforms, so up to two.' : 'They split the app between them and never repeat a screen.'}>
          <div className="flex items-center justify-between gap-3">
            <Button size="icon-sm" onClick={() => setExplorers((n) => Math.max(1, n - 1))} disabled={explorers <= 1} aria-label="One explorer fewer"><Minus /></Button>
            <span className="flex flex-col items-center">
              <span className="text-[30px] font-bold leading-9 tabular-nums tracking-[-0.02em] text-fg">{explorers}</span>
              <span className="text-xs text-muted">{explorers === 1 ? 'explorer' : 'explorers'}, {STRATEGY.find((s) => s.value === strategy).label.toLowerCase()}</span>
            </span>
            <Button size="icon-sm" onClick={() => setExplorers((n) => Math.min(max, n + 1))} disabled={explorers >= max} aria-label="One explorer more"><Plus /></Button>
          </div>
          <div className="flex gap-1" aria-hidden="true">
            {Array.from({ length: max }, (_, i) => <span key={i} className={cn('h-1 flex-1 rounded-full transition-colors duration-200', i < explorers ? 'bg-accent' : 'bg-muted-bg')} />)}
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            <Field label="Strategy"><Select value={strategy} onValueChange={setStrategy} options={STRATEGY} aria-label="Strategy" renderValue={(o) => <span className="truncate">{o.label}</span>} /></Field>
            <Field label="Time limit"><Select value={minutes} onValueChange={setMinutes} options={opts.minutes.map((m) => ({ value: String(m), label: `${m} minutes` }))} aria-label="Time limit" /></Field>
          </div>
        </Section>

        <Section icon={<KeyRound />} title="Signing in" hint="The test account the explorers use when the app asks.">
          <Select value={account} onValueChange={setAccount} options={accountOptions} aria-label="Test account" />
          <label className="flex cursor-pointer items-center justify-between gap-3 text-[13px] text-fg-2">
            Give each explorer its own part (and account)
            <Switch checked={each} onCheckedChange={setEach} />
          </label>
          {each && (
            <ol className="m-0 flex list-none flex-col gap-2 p-0">
              {plan.map((p, i) => (
                <li key={i} className="flex flex-col gap-1.5 rounded-[10px] border border-line p-2.5">
                  <span className="text-xs font-semibold text-muted">Explorer {i + 1}</span>
                  <Input value={p.focus} onChange={(e) => setPlan((all) => all.map((x, j) => (j === i ? { ...x, focus: e.target.value } : x)))}
                    placeholder={i === 0 ? 'e.g. Checkout and payments' : i === 1 ? 'e.g. Account and settings' : 'e.g. Search and filters'} aria-label={`Explorer ${i + 1} focus`} />
                  <Select value={p.accountId || account} onValueChange={(v) => setPlan((all) => all.map((x, j) => (j === i ? { ...x, accountId: v } : x)))}
                    options={accountOptions} aria-label={`Explorer ${i + 1} test account`} />
                </li>
              ))}
            </ol>
          )}
        </Section>

        {!each && (
          <Field label="Focus areas" optional hint="One per line. Each explorer takes its share; empty means the whole app.">
            <Textarea rows={2} value={focus} onChange={(e) => setFocus(e.target.value)} placeholder={'Checkout\nAccount settings'} />
          </Field>
        )}
        <Field label="How to explore" optional hint="In your words, added to the strategy.">
          <Textarea rows={2} value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="After each main button, go back before going forward twice" />
        </Field>
        {web.length > 0 && places.length > 0 && (
          <Field label="Explore from" optional hint="The country the app sees, with its language and time zone.">
            <PlacePicker places={places} value={from} onChange={(v) => setFrom(v.slice(-1))} max={1} aria-label="Explore from" />
          </Field>
        )}
        <Field label="Never touch" hint="Explorers skip these, whatever they find.">
          <Textarea rows={4} value={avoid} onChange={(e) => setAvoid(e.target.value)} />
        </Field>
        <div className="flex flex-col gap-2.5 rounded-[14px] border border-line p-3.5">
          <label className="flex cursor-pointer items-start justify-between gap-3 text-[13px] text-fg-2">
            <span className="flex items-start gap-2"><ShieldOff className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden="true" /><span>Allow creating test data<span className="block text-xs text-muted">Explorers may add and change records to see forms work.</span></span></span>
            <Switch checked={allowChanges} onCheckedChange={setAllowChanges} />
          </label>
          <label className="flex cursor-pointer items-start justify-between gap-3 text-[13px] text-fg-2">
            <span className="flex items-start gap-2"><Target className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden="true" /><span>Check accessibility on every screen<span className="block text-xs text-muted">Serious and critical WCAG issues become problems on the map.</span></span></span>
            <Switch checked={a11y} onCheckedChange={setA11y} disabled={!web.length} />
          </label>
        </div>
        {error && <Message tone="danger" onClose={() => setError(null)}>{error}</Message>}
      </div>
      <div className="flex shrink-0 flex-col gap-1.5 border-0 border-t border-solid border-line px-4 py-3">
        <Button variant="primary" size="lg" className="w-full" loading={busy} disabled={!ready} onClick={launch}>
          {!busy && <Compass aria-hidden="true" />}Launch {plural(count, 'explorer')}
        </Button>
        <p className="m-0 text-center text-xs text-muted">
          {missing.length ? `Pick a build for ${missing.map((p) => (p === 'ios' ? 'iPhone' : 'Android')).join(' and ')}.` : `About ${minutes} minutes. Watch any explorer live while it works.`}
        </p>
      </div>
    </div>
  );
}

// One explorer's state as a mark: working (a turning ring), done, stopped.
function ExplorerMark({ state }) {
  if (state === 'queued' || state === 'running') return <Loader2 className="size-[18px] shrink-0 animate-spin text-accent-text" aria-label="Exploring" />;
  if (state === 'finished') return <StatusMark tone="success" size={18} label="Done" />;
  if (state === 'error') return <StatusMark tone="danger" size={18} label="Stopped with an error" />;
  return <StatusMark tone="neutral" size={18} label="Stopped" />;
}

export function ExplorationStatus({ exploration: e, onClose, onWatch, watching, onStopped }) {
  const [busy, setBusy] = useState(false);
  const running = e.state === 'running';
  const s = e.summary || {};
  const stop = async () => {
    setBusy(true);
    try { onStopped?.((await stopExploration(e.id)).exploration); } finally { setBusy(false); }
  };
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 items-start gap-3 border-0 border-b border-solid border-line px-4 py-3.5">
        <div className="min-w-0 flex-1">
          <h3 className="m-0 text-[16px] font-bold leading-6 tracking-[-0.01em]">{running ? 'Exploring' : e.state === 'cancelled' ? 'Exploration stopped' : 'Exploration done'}</h3>
          <p className="m-0 text-[13px] text-muted">{e.appLabel}, {plural(e.explorers.length, 'explorer')}, started {ago(e.createdAt)}</p>
        </div>
        {onClose && <Button variant="subtle" size="icon-sm" onClick={onClose} aria-label="Close"><X /></Button>}
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-4 py-4">
        <dl className="m-0 grid grid-cols-3 gap-2">
          {[['Screens', s.screens ?? 0], ['New', s.newScreens?.length ?? 0], ['Problems', s.problems ?? 0]].map(([k, v]) => (
            <div key={k} className="rounded-[12px] border border-line px-3 py-2">
              <dt className="text-xs text-muted">{k}</dt>
              <dd className={cn('m-0 text-[20px] font-bold tabular-nums', k === 'Problems' && v ? 'text-danger-text' : 'text-fg')}>{v}</dd>
            </div>
          ))}
        </dl>
        <ol className="m-0 flex list-none flex-col gap-2 p-0">
          {e.explorers.map((x) => (
            <li key={x.runId} className={cn('flex flex-col gap-1.5 rounded-[12px] border px-3 py-2.5', watching === x.runId ? 'border-accent' : 'border-line')}>
              <div className="flex items-center gap-2.5">
                <ExplorerMark state={x.state} />
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-semibold text-fg">Explorer {x.explorer}<span className="ml-1.5 font-normal text-muted">{x.stateLabel}</span></span>
                  {x.focus && <span className="block truncate text-xs text-muted" title={x.focus}>{x.focus}</span>}
                </span>
                {x.live && onWatch && (
                  <Button size="sm" variant={watching === x.runId ? 'primary' : 'secondary'} onClick={() => onWatch(watching === x.runId ? null : x.runId)}>
                    <Eye aria-hidden="true" />{watching === x.runId ? 'Watching' : 'Watch live'}
                  </Button>
                )}
              </div>
              <span className="flex flex-wrap items-center gap-x-3 pl-[28px] text-xs text-muted">
                <span>{plural(x.visited, 'screen')}</span>
                <span className={x.problems ? 'font-medium text-danger-text' : ''}>{plural(x.problems, 'problem')}</span>
                {x.screens?.map((sc) => <span key={sc} className="inline-flex items-center gap-1">{sc === 'android' ? <AndroidLogo className="size-3" /> : sc === 'ios' ? <AppleLogo className="size-3" /> : null}{{ desktop: 'Desktop', phone: 'Phone size', tablet: 'Tablet', android: 'Android', ios: 'iPhone' }[sc] || sc}</span>)}
                {x.account && <span>as {x.account}</span>}
              </span>
              {(x.lastStep || x.error) && (
                <span className={cn('truncate pl-[28px] text-xs', x.error ? 'text-danger-text' : 'text-fg-2')} title={x.error || x.lastStep}>{x.error || x.lastStep}</span>
              )}
            </li>
          ))}
        </ol>
        {s.newScreens?.length > 0 && (
          <div className="flex flex-col gap-1">
            <span className="text-xs font-semibold uppercase tracking-[0.04em] text-muted">New on the map</span>
            <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
              {s.newScreens.slice(0, 8).map((n) => (
                <li key={n.path} className="flex items-center gap-2 text-[13px]"><Check className="size-3.5 text-success-text" aria-hidden="true" /><span className="font-mono text-[12.5px] text-fg">{n.path}</span>{n.title && <span className="truncate text-muted">{n.title}</span>}</li>
              ))}
            </ul>
          </div>
        )}
        {Object.values(s.notes || {}).length > 0 && !running && (
          <div className="flex flex-col gap-1">
            <span className="text-xs font-semibold uppercase tracking-[0.04em] text-muted">What the explorers said</span>
            {Object.entries(s.notes).map(([k, v]) => <p key={k} className="m-0 text-[13px] leading-5 text-fg-2"><span className="font-semibold text-fg">Explorer {k}: </span>{v}</p>)}
          </div>
        )}
      </div>
      <div className="flex shrink-0 items-center justify-between gap-2 border-0 border-t border-solid border-line px-4 py-3">
        {running ? <Button size="sm" loading={busy} onClick={stop}>{!busy && <Square aria-hidden="true" />}Stop all</Button> : <span />}
        {onClose && <Button variant={running ? 'subtle' : 'primary'} size="sm" onClick={onClose}>{running ? 'Hide' : 'Done'}</Button>}
      </div>
    </div>
  );
}
