// The same check on two platforms, side by side (backend platforms.py, runner platforms.py):
// iPhone next to Android, or Chrome next to another browser.
//
// When a run checks a criterion on both, the screens each tester ended on are compared: one over
// the other with a slider (or next to each other), the differences boxed and numbered on each
// platform's own picture, and listed. What is only each platform's own look (a back arrow, a
// switch's style) is set apart as normal. A person can mark a difference as expected on these
// platforms; TestNinja remembers it for the app, and later runs mark it on their own.
import React, { useEffect, useState } from 'react';
import { Check, ChevronDown, Equal } from 'lucide-react';
import { markPlatformExpected } from '../api.js';
import { cn, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card } from '@/components/ui/controls';
import { ScreenLogo } from '@/components/brands';
import { StatusMark } from '@/components/kit';
import { Compare, DiffList } from '@/components/compare';

// On the pictures themselves a short name, so two chips fit side by side in a narrow panel.
const SHORT = { ios: 'iPhone', android: 'Android', desktop: 'Chrome', phone: 'Chrome', tablet: 'Chrome', firefox: 'Firefox', edge: 'Edge', safari: 'Safari' };

const KIND = { missing: 'Missing', wording: 'Wording', control: 'Control', state: 'State', order: 'Order', layout: 'Layout', style: 'Style', content: 'Content' };

export function pairTitle(checks) {
  const pairs = new Set(checks.map((c) => `${c.a.screen}|${c.b.screen}`));
  if (pairs.size === 1) {
    const c = checks[0];
    if (c.a.screen === 'ios' && c.b.screen === 'android') return 'iPhone next to Android';
    return `${c.a.label} next to ${c.b.label}`;
  }
  return 'Across platforms';
}

export function platformBoxes(check, showNormal) {
  const left = [];
  const right = [];
  for (const d of check.differences || []) {
    if (d.platformNormal && !showNormal) continue;
    const tone = d.expected || d.platformNormal ? 'muted' : 'diff';
    if (d.a) left.push({ n: d.n, tone, ...d.a });
    if (d.b) right.push({ n: d.n, tone, ...d.b });
  }
  return { left, right };
}

export default function Platforms({ checks: initial, readOnly }) {
  const [checks, setChecks] = useState(initial);
  useEffect(() => setChecks(initial), [initial]);
  if (!checks?.length) return null;
  const different = checks.filter((c) => c.counts.real > 0);
  const same = checks.filter((c) => c.counts.real === 0);
  const total = different.reduce((a, c) => a + c.counts.real, 0);
  const update = (next) => setChecks((cur) => cur.map((c) => (c.id === next.id ? next : c)));
  return (
    <section className="flex flex-col gap-3" aria-label={pairTitle(checks)}>
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h3 className="m-0 text-[17px] font-bold leading-6 tracking-[-0.01em]">{pairTitle(checks)}</h3>
        <span className="text-[13px] text-muted">
          {plural(checks.length, 'check')} compared
          {total ? <>, <strong className="font-semibold text-danger-text">{plural(total, 'difference')}</strong> to look at</> : ', the same on both'}
        </span>
      </div>
      {different.map((c) => <PlatformCheck key={c.id} check={c} readOnly={readOnly} onUpdate={update} />)}
      {same.length > 0 && (
        <ul className="m-0 list-none divide-y divide-line overflow-hidden rounded-[14px] border border-line p-0">
          {same.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-[13px]">
              <StatusMark tone={c.state === 'failed' ? 'neutral' : 'success'} size={16} />
              <span className="min-w-0 flex-1 truncate text-fg">{(c.criterion || c.path || '').split('\n')[0]}</span>
              <span className="flex items-center gap-1.5 text-xs text-muted">
                <ScreenLogo screen={c.a.screen} className="size-3.5" />{c.a.label}<Equal className="size-3" aria-hidden="true" /><ScreenLogo screen={c.b.screen} className="size-3.5" />{c.b.label}
              </span>
              <span className="text-xs text-muted">{c.state === 'failed' ? 'Not compared' : c.counts.expected ? `Same, ${plural(c.counts.expected, 'expected difference')}` : 'Same on both'}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function PlatformCheck({ check, readOnly, onUpdate, compact }) {
  const [hover, setHover] = useState(null);
  const [showNormal, setShowNormal] = useState(false);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const diffs = check.differences || [];
  const real = diffs.filter((d) => !d.platformNormal);
  const normal = diffs.filter((d) => d.platformNormal);
  const { left, right } = platformBoxes(check, showNormal);
  const mark = async (d, expected) => {
    setBusy(d.n);
    try { const res = await markPlatformExpected(check.id, d.n, expected); if (res?.check) onUpdate?.(res.check); setError(null); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const row = (d) => ({ n: d.n, what: d.what, kind: d.kind, expected: d.expected, platformNormal: d.platformNormal,
    tone: d.expected || d.platformNormal ? 'muted' : 'diff', quiet: d.expected || d.platformNormal,
    sub: d.platformNormal ? 'How each platform looks by its own conventions' : d.expected ? 'Marked as expected on these platforms' : null });
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        <div className="min-w-[200px] flex-1">
          <span className="line-clamp-2 text-[14px] font-semibold leading-5 text-fg">{(check.criterion || check.path || 'Screen').split('\n')[0]}</span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs text-muted">
            <ScreenLogo screen={check.a.screen} className="size-3.5" />{check.a.label}
            <span aria-hidden="true" className="px-0.5">next to</span>
            <ScreenLogo screen={check.b.screen} className="size-3.5" />{check.b.label}
          </span>
        </div>
        {real.filter((d) => !d.expected).length
          ? <Badge tone="danger" size="sm">{plural(real.filter((d) => !d.expected).length, 'difference')}</Badge>
          : <Badge tone="success" size="sm"><Check aria-hidden="true" />Same on both</Badge>}
      </div>
      <div className="border-t border-line px-4 py-3.5">
        <Compare left={{ src: check.a.imageUrl, width: check.a.width, height: check.a.height, label: SHORT[check.a.screen] || check.a.label, alt: check.a.label, icon: <ScreenLogo screen={check.a.screen} /> }}
          right={{ src: check.b.imageUrl, width: check.b.width, height: check.b.height, label: SHORT[check.b.screen] || check.b.label, alt: check.b.label, icon: <ScreenLogo screen={check.b.screen} /> }}
          leftBoxes={left} rightBoxes={right} hover={hover} onHover={setHover} maxHeight={compact ? 420 : 560}
          toolbar={check.summary ? <p className="m-0 text-[13px] leading-5 text-fg-2">{check.summary}</p> : null} />
      </div>
      {diffs.length > 0 && (
        <div className="flex flex-col gap-2 border-t border-line px-4 py-3.5">
          {error && <p className="m-0 text-xs text-danger-text">{error}</p>}
          <DiffList items={real.map(row)} hover={hover} onHover={setHover}
            render={(d) => (
              <span className="flex shrink-0 items-center gap-2">
                <Badge tone="outline" size="sm" className="hidden @md:inline-flex">{KIND[d.kind] || 'Difference'}</Badge>
                {!readOnly && (
                  <Button variant={d.expected ? 'subtle' : 'secondary'} size="sm" loading={busy === d.n}
                    title={d.expected ? 'Count it as a difference again' : 'Expected on these platforms: TestNinja will not flag it again for this app'}
                    onClick={() => mark(d, !d.expected)}>
                    {d.expected ? 'Undo' : 'Expected'}
                  </Button>
                )}
              </span>
            )}
            empty={<p className="m-0 text-[13px] text-muted">No difference beyond each platform’s own look.</p>} />
          {normal.length > 0 && (
            <div className="flex flex-col gap-1.5">
              <button type="button" onClick={() => setShowNormal((v) => !v)} aria-expanded={showNormal}
                className="inline-flex items-center gap-1 self-start border-0 bg-transparent p-0 text-xs font-medium text-muted hover:text-fg">
                <ChevronDown className={cn('size-3.5 transition-transform duration-150', showNormal && 'rotate-180')} aria-hidden="true" />
                {plural(normal.length, 'difference')} that {normal.length === 1 ? 'is' : 'are'} normal on these platforms
              </button>
              {showNormal && <DiffList items={normal.map(row)} hover={hover} onHover={setHover} />}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
