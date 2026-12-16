// Mobile app testing in the results panel: picking the app build and device for each phone,
// the phones' recordings side by side, and each criterion's result per device.
//
// A run tests a mobile app by installing its build on a cloud Android emulator and/or an iPhone
// simulator (the screens "android" and "ios"). Each phone records its own video, and a result's
// startedAt/judgedAt point into the recording of the phone it was checked on.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, Link2, Loader2, Pause, Play, Upload } from 'lucide-react';
import { linkBuild, uploadBuild } from '@/api.js';
import { ago, clock, cn, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Input } from '@/components/ui/controls';
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, Tooltip } from '@/components/ui/overlays';
import { Select } from '@/components/ui/select';
import { STATUS, StatusMark, TONE_FILL, TONE_TEXT } from '@/components/kit';

// ------------------------------------------------------------------ platforms

// Simple one-colour marks, drawn in the current text colour.
export function AndroidGlyph({ className }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true" fill="currentColor">
      <path d="M17.6 9.48 19.44 6.3a.38.38 0 0 0-.66-.38l-1.86 3.22a11.4 11.4 0 0 0-9.84 0L5.22 5.92a.38.38 0 1 0-.66.38L6.4 9.48A10.8 10.8 0 0 0 1 18h22a10.8 10.8 0 0 0-5.4-8.52ZM7 15.25a1.25 1.25 0 1 1 0-2.5 1.25 1.25 0 0 1 0 2.5Zm10 0a1.25 1.25 0 1 1 0-2.5 1.25 1.25 0 0 1 0 2.5Z" />
    </svg>
  );
}
export function AppleGlyph({ className }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true" fill="currentColor">
      <path d="M16.37 12.62c-.02-2.4 1.96-3.55 2.05-3.6-1.12-1.64-2.86-1.86-3.47-1.88-1.47-.15-2.88.87-3.63.87-.76 0-1.9-.85-3.13-.83a4.63 4.63 0 0 0-3.9 2.38c-1.68 2.9-.43 7.18 1.19 9.53.8 1.15 1.74 2.44 2.97 2.39 1.2-.05 1.65-.77 3.1-.77 1.43 0 1.85.77 3.11.75 1.29-.02 2.1-1.16 2.88-2.32a10.1 10.1 0 0 0 1.31-2.69 4.18 4.18 0 0 1-2.48-3.83ZM14 5.58A4.2 4.2 0 0 0 14.97 2.5a4.3 4.3 0 0 0-2.8 1.45 4 4 0 0 0-1 2.98A3.56 3.56 0 0 0 14 5.58Z" />
    </svg>
  );
}

export const PLATFORMS = {
  android: { label: 'Android', Glyph: AndroidGlyph, file: '.apk', accept: '.apk' },
  ios: { label: 'iPhone', Glyph: AppleGlyph, file: 'simulator .app in a .zip', accept: '.zip' },
};
export const isPhone = (screen) => screen === 'android' || screen === 'ios';
// A criterion without its Markdown marks, for one-line labels.
export const plain = (text = '') => text.replace(/\*\*|__|`/g, '').replace(/\[([^\]]+)\]\([^)]+\)/g, '$1');

const MODEL_NAMES = {
  phone: 'Phone', tablet: 'Tablet', foldable: 'Foldable', iphone: 'iPhone 16 Pro', 'iphone-se': 'iPhone SE',
  'iphone-17e': 'iPhone 17e', 'iphone-16-pro-max': 'iPhone 16 Pro Max', ipad: 'iPad', 'ipad-pro-13': 'iPad Pro 13"',
};
export const deviceName = (platform, device) => {
  if (!device) return PLATFORMS[platform]?.label;
  const os = platform === 'android' ? 'Android' : device.model?.startsWith('ipad') ? 'iPadOS' : 'iOS';
  const model = platform === 'android' ? `Android ${(MODEL_NAMES[device.model] || 'phone').toLowerCase()}` : MODEL_NAMES[device.model] || 'iPhone';
  return `${model}, ${os} ${device.os}`;
};

// "Tasks 1.4 (12)" for a build or a run's build summary.
export function buildName(b) {
  if (!b) return '';
  const name = b.appName || b.name || b.appId || b.fileName || 'App build';
  const version = b.version && b.buildNumber && b.buildNumber !== b.version ? `${b.version} (${b.buildNumber})` : b.version;
  return version ? `${name} ${version}` : name;
}
const SOURCE = { pipeline: 'From the pipeline', upload: 'Uploaded', link: 'From a link' };
function buildMeta(b) {
  const bits = [SOURCE[b.source] || 'Build'];
  if (b.commit) bits.push(`commit ${b.commit.slice(0, 7)}`);
  if (b.pullRequest) bits.push(`#${b.pullRequest}`);
  if (b.createdAt) bits.push(ago(b.createdAt));
  return bits.join(' · ');
}

// ------------------------------------------------------------------ picking builds and devices

// One phone's build: the chosen build as a card, with a menu of this work item's builds, the
// site's recent ones, an upload and a pasted link.
export function BuildPicker({ platform, issueKey, builds = [], recent = [], value, onChange, onAdded }) {
  const p = PLATFORMS[platform];
  const mine = builds.filter((b) => b.platform === platform && b.state === 'ready');
  const others = recent.filter((b) => b.platform === platform && b.state === 'ready');
  const chosen = [...mine, ...others].find((b) => b.id === value);
  const file = useRef(null);
  const [progress, setProgress] = useState(null);
  const [linking, setLinking] = useState(false);
  const [url, setUrl] = useState('');
  const [appId, setAppId] = useState('');
  const [error, setError] = useState(null);

  const upload = async (f) => {
    if (!f) return;
    setError(null);
    setProgress(0);
    try {
      const res = await uploadBuild(issueKey, f, setProgress);
      if (res.build.state !== 'ready') throw new Error(res.build.problem || 'The build could not be used.');
      onAdded(res.build);
    } catch (err) {
      setError(err.message);
    } finally {
      setProgress(null);
      if (file.current) file.current.value = '';
    }
  };
  const saveLink = async () => {
    setError(null);
    try {
      const res = await linkBuild(issueKey, platform, url.trim(), appId.trim() || undefined);
      onAdded(res.build);
      setLinking(false);
      setUrl('');
      setAppId('');
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="flex flex-col gap-2">
      <div className={cn('flex min-h-[58px] items-center gap-3 rounded-xl border px-3 py-2.5', chosen ? 'border-line' : 'border-dashed border-line-strong')}>
        <span className="flex size-9 shrink-0 items-center justify-center rounded-[10px] bg-muted-bg text-fg"><p.Glyph className="size-[18px]" /></span>
        <span className="flex min-w-0 flex-1 flex-col">
          {progress != null ? (
            <>
              <span className="text-[13px] font-semibold">Uploading {Math.round(progress * 100)}%</span>
              <span className="mt-1 h-1 overflow-hidden rounded-full bg-line"><span className="block h-full rounded-full bg-accent transition-[width]" style={{ width: `${Math.round(progress * 100)}%` }} /></span>
            </>
          ) : chosen ? (
            <>
              <span className="truncate text-[13px] font-semibold">{buildName(chosen)}</span>
              <span className="truncate text-xs text-muted">{chosen.appId ? `${chosen.appId} · ` : ''}{buildMeta(chosen)}</span>
            </>
          ) : (
            <>
              <span className="text-[13px] font-semibold">No {p.label} build yet</span>
              <span className="text-xs text-muted">Upload an {p.file}, paste a link, or add the TestNinja step to your pipeline.</span>
            </>
          )}
        </span>
        <Menu>
          <MenuTrigger asChild>
            <Button size="sm" disabled={progress != null}>{chosen ? 'Change' : 'Add build'}<ChevronDown aria-hidden="true" /></Button>
          </MenuTrigger>
          <MenuContent className="w-[320px]">
            {[...mine, ...others.slice(0, 6)].map((b) => (
              <MenuItem key={b.id} onSelect={() => onChange(b.id)} icon={b.id === value ? <Check /> : <span className="size-4" />}>
                <span className="flex min-w-0 flex-col">
                  <span className="truncate font-medium">{buildName(b)}</span>
                  <span className="truncate text-xs text-muted">{b.issueKey && b.issueKey !== issueKey ? `${b.issueKey} · ` : ''}{buildMeta(b)}</span>
                </span>
              </MenuItem>
            ))}
            {(mine.length > 0 || others.length > 0) && <MenuSeparator />}
            <MenuItem icon={<Upload />} onSelect={() => file.current?.click()}>Upload {p.file === '.apk' ? 'an .apk' : 'a simulator build'}…</MenuItem>
            <MenuItem icon={<Link2 />} onSelect={() => setLinking(true)}>Paste a download link…</MenuItem>
          </MenuContent>
        </Menu>
        <input ref={file} type="file" accept={p.accept} className="hidden" onChange={(e) => upload(e.target.files?.[0])} />
      </div>
      {linking && (
        <div className="flex flex-col gap-2 rounded-xl border border-line p-3">
          <Input value={url} mono placeholder={`https://…/app${platform === 'android' ? '.apk' : '.app.zip'}`} onChange={(e) => setUrl(e.target.value)} autoFocus />
          <Input value={appId} mono placeholder={platform === 'android' ? 'Package name, such as com.acme.tasks (optional)' : 'Bundle id, such as com.acme.tasks (optional)'} onChange={(e) => setAppId(e.target.value)} />
          <div className="flex justify-end gap-2">
            <Button variant="subtle" size="sm" onClick={() => setLinking(false)}>Cancel</Button>
            <Button size="sm" variant="primary" disabled={!/^https:\/\/\S+/.test(url.trim())} onClick={saveLink}>Use this link</Button>
          </div>
        </div>
      )}
      {error && <p className="m-0 text-xs leading-[18px] text-danger-text">{error}</p>}
    </div>
  );
}

// One phone's model and OS version.
export function DeviceSelect({ platform, device, models = [], osVersions = [], onChange }) {
  const options = models.flatMap((m) => osVersions
    .filter((v) => platform !== 'ios' || !['ipad', 'ipad-pro-13'].includes(m) || Number(v) >= 26)
    .filter((v) => platform !== 'ios' || ['iphone', 'ipad', 'ipad-pro-13'].includes(m) || v === '27')
    .filter((v) => platform !== 'android' || m !== 'tablet' || ['14', '15'].includes(v))
    .map((v) => ({ value: `${m}|${v}`, label: deviceName(platform, { model: m, os: v }) })));
  const value = device ? `${device.model}|${device.os}` : options[0]?.value;
  return (
    <Select value={value} aria-label={`${PLATFORMS[platform].label} device`} options={options}
      onValueChange={(v) => { const [model, os] = v.split('|'); onChange({ model, os }); }} />
  );
}

// ------------------------------------------------------------------ the phones side by side

// Each phone's recording in a device frame, side by side. "Play both" starts them together;
// picking a criterion moves every phone to its own check of that criterion, so the same step
// can be compared on Android and iPhone.
export const DevicePlayer = React.forwardRef(function DevicePlayer({ recordings, results, devices, onPick, playing, onPlaying }, ref) {
  const videos = useRef({});
  const [times, setTimes] = useState({});
  const [running, setRunning] = useState(false);
  const ordered = useMemo(() => [...recordings].sort((a, b) => (a.screen === 'android' ? -1 : b.screen === 'android' ? 1 : 0)), [recordings]);
  const chapters = useMemo(() => Object.fromEntries(ordered.map((rec) => [rec.screen, results
    .filter((r) => r.screen === rec.screen && r.startedAt != null && r.judgedAt != null)
    .sort((a, b) => a.startedAt - b.startedAt)])), [ordered, results]);

  const seekAll = (criterion, first) => {
    ordered.forEach((rec) => {
      const v = videos.current[rec.screen];
      const c = chapters[rec.screen].find((r) => r.criterion === criterion);
      if (!v || !c) return;
      v.currentTime = c.startedAt;
      v.play().catch(() => {});
    });
    if (first) setRunning(true);
  };
  const frame = useRef(null);
  React.useImperativeHandle(ref, () => ({
    seek: (r) => {
      seekAll(r.criterion, true);
      frame.current?.scrollIntoView({ block: 'start', behavior: 'smooth' });
    },
  }));

  const toggle = () => {
    const vs = ordered.map((rec) => videos.current[rec.screen]).filter(Boolean);
    if (running) { vs.forEach((v) => v.pause()); setRunning(false); return; }
    const ended = vs.every((v) => v.ended || v.currentTime >= (v.duration || 0) - 0.2);
    vs.forEach((v) => { if (ended) v.currentTime = 0; v.play().catch(() => {}); });
    setRunning(true);
  };
  const tick = (screen) => {
    const v = videos.current[screen];
    setTimes((t) => ({ ...t, [screen]: v.currentTime }));
    const c = chapters[screen].find((r) => v.currentTime >= r.startedAt && v.currentTime <= r.judgedAt + 0.5);
    if (!v.paused) onPlaying?.(c ? c.position : null);
  };
  useEffect(() => {
    const onEnd = () => {
      if (ordered.every((rec) => videos.current[rec.screen]?.paused)) setRunning(false);
    };
    const vs = Object.values(videos.current);
    vs.forEach((v) => v?.addEventListener('pause', onEnd));
    return () => vs.forEach((v) => v?.removeEventListener('pause', onEnd));
  }, [ordered]);

  // The criteria every phone checked, in order, for the shared chapter buttons.
  const shared = useMemo(() => {
    const seen = new Map();
    ordered.forEach((rec) => chapters[rec.screen].forEach((r) => {
      if (!seen.has(r.criterion)) seen.set(r.criterion, []);
      seen.get(r.criterion).push(r);
    }));
    return [...seen.entries()];
  }, [ordered, chapters]);

  return (
    <div ref={frame} className="scroll-mt-2">
    <Card as="figure" className="m-0 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          <span className="text-[15px] font-semibold">{ordered.length > 1 ? 'Both phones, side by side' : 'Phone recording'}</span>
          <Badge tone="neutral" size="sm">{plural(ordered.length, 'device')}</Badge>
        </div>
        <Button size="sm" variant={running ? 'secondary' : 'primary'} onClick={toggle}>
          {running ? <Pause className="fill-current" aria-hidden="true" /> : <Play className="fill-current" aria-hidden="true" />}
          {running ? 'Pause' : ordered.length > 1 ? 'Play both' : 'Play'}
        </Button>
      </div>
      <div className={cn('grid gap-5 bg-muted-bg px-4 py-5', ordered.length > 1 && '@lg:grid-cols-2')}>
        {ordered.map((rec) => {
          const p = PLATFORMS[rec.screen] || PLATFORMS.android;
          const list = chapters[rec.screen];
          const mine = results.filter((r) => r.screen === rec.screen);
          const bad = mine.filter((r) => r.status === 'failed').length;
          const passed = mine.filter((r) => r.status === 'passed' || r.status === 'overridden').length;
          const t = times[rec.screen] || 0;
          const length = rec.seconds || 0;
          return (
            <div key={rec.screen} className="flex min-w-0 flex-col items-center gap-3">
              <div className={cn('relative w-full max-w-[270px] rounded-[30px] bg-[#1e1f21] p-[7px] shadow-[0_1px_2px_rgba(30,31,33,0.25)]', rec.screen === 'ios' && 'rounded-[38px]')}>
                <video ref={(el) => { videos.current[rec.screen] = el; }} src={rec.url} preload="metadata" playsInline muted
                  className={cn('block aspect-[9/19.5] w-full bg-black object-cover', rec.screen === 'ios' ? 'rounded-[31px]' : 'rounded-[23px]')}
                  onTimeUpdate={() => tick(rec.screen)} onClick={toggle} />
              </div>
              <div className="flex w-full max-w-[340px] flex-col gap-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex min-w-0 items-center gap-1.5 text-[13px] font-semibold">
                    <p.Glyph className="size-4 shrink-0 text-fg-2" />
                    <span className="truncate">{rec.device || (devices?.[rec.screen] ? deviceName(rec.screen, devices[rec.screen]) : p.label)}</span>
                  </span>
                  <span className={cn('shrink-0 text-xs font-semibold', bad ? 'text-danger-text' : 'text-success-text')}>
                    {bad ? `${bad} failed` : `${passed} of ${mine.length} passed`}
                  </span>
                </div>
                {length > 0 && (
                  <div className="relative h-1.5 rounded-full bg-line" aria-hidden="true">
                    {list.map((c) => (
                      <span key={c.position} className="absolute inset-y-0 rounded-full"
                        style={{ left: `${(100 * c.startedAt) / length}%`, width: `${Math.max(1, (100 * (c.judgedAt - c.startedAt)) / length)}%`, background: TONE_FILL[STATUS[c.status]?.tone] }} />
                    ))}
                    <span className="absolute -top-[5px] h-4 w-1 -translate-x-1/2 rounded-sm bg-fg transition-[left] duration-200" style={{ left: `${Math.min(100, (100 * t) / length)}%` }} />
                  </div>
                )}
                <span className="font-mono text-xs text-muted">{clock(t)} / {clock(length)}</span>
              </div>
            </div>
          );
        })}
      </div>
      {shared.length > 0 && (
        <figcaption className="flex flex-col gap-2 px-4 pb-4 pt-3.5">
          <span className="text-xs font-semibold text-fg-2">Jump every phone to</span>
          <div className="grid gap-2 @md:grid-cols-2">
            {shared.map(([criterion, rows]) => {
              const on = rows.some((r) => r.position === playing);
              return (
                <button key={criterion} type="button" title={plain(criterion)} onClick={() => { seekAll(criterion, true); onPick?.(rows[0], true); }}
                  className={cn('flex min-w-0 flex-col gap-1 rounded-[10px] border bg-surface px-3 py-2 text-left transition-colors duration-150 hover:bg-muted-bg',
                    on ? 'border-fg outline outline-1 outline-fg' : 'border-line')}>
                  <span className="truncate text-[13px] font-semibold text-fg">{plain(criterion)}</span>
                  <span className="flex flex-wrap gap-x-3 gap-y-1">
                    {rows.map((r) => {
                      const P = PLATFORMS[r.screen];
                      return (
                        <span key={r.position} className={cn('inline-flex items-center gap-1 text-xs', TONE_TEXT[STATUS[r.status]?.tone] || 'text-muted')}>
                          <P.Glyph className="size-3.5" />{STATUS[r.status]?.label} at {clock(r.startedAt)}
                        </span>
                      );
                    })}
                  </span>
                </button>
              );
            })}
          </div>
        </figcaption>
      )}
    </Card>
    </div>
  );
});

// ------------------------------------------------------------------ results by device

// Every criterion against every screen and phone of the run: where it passed and where not.
export function ResultsMatrix({ results, screens, screenInfo, onPick }) {
  const rows = useMemo(() => {
    const byCriterion = new Map();
    [...results].sort((a, b) => a.position - b.position).forEach((r) => {
      if (!byCriterion.has(r.criterion)) byCriterion.set(r.criterion, {});
      byCriterion.get(r.criterion)[r.screen] = r;
    });
    return [...byCriterion.entries()];
  }, [results]);
  // Different results on different screens, once every screen has one.
  const differs = (cells) => {
    const all = Object.values(cells);
    return all.length > 1 && all.every((r) => r.status !== 'pending') && new Set(all.map((r) => r.status)).size > 1;
  };
  return (
    <Card className="overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-xs text-muted">
              <th className="px-4 py-2.5 font-semibold">Criterion</th>
              {screens.map((s) => {
                const info = screenInfo(s);
                return (
                  <th key={s} className="w-[92px] px-2 py-2.5 text-center font-semibold">
                    <span className="inline-flex items-center gap-1.5"><info.Icon className="size-3.5" />{info.label}</span>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map(([criterion, cells]) => (
              <tr key={criterion} className="border-b border-line last:border-0">
                <td className="max-w-0 px-4 py-2.5">
                  <span className="flex items-center gap-2">
                    <span className="truncate" title={plain(criterion)}>{plain(criterion)}</span>
                    {differs(cells) && <Badge tone="warning" size="sm">Differs</Badge>}
                  </span>
                </td>
                {screens.map((s) => {
                  const r = cells[s];
                  return (
                    <td key={s} className="px-2 py-2 text-center">
                      {r ? (
                        <Tooltip content={`${screenInfo(s).label}: ${STATUS[r.status]?.label || r.status}`}>
                          <button type="button" onClick={() => onPick(r)} aria-label={`${criterion} on ${screenInfo(s).label}: ${STATUS[r.status]?.label}`}
                            className="inline-flex size-8 items-center justify-center rounded-lg border-0 bg-transparent hover:bg-muted-bg">
                            {r.status === 'pending' ? <Loader2 className="size-4 animate-spin text-muted" /> : <StatusMark tone={STATUS[r.status]?.tone} size={18} />}
                          </button>
                        </Tooltip>
                      ) : <span className="text-faint">–</span>}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
