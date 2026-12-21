// The quality report: every run of a period rolled into one view (quality.py).
//
//   tiles          pass rate, new failures, always failing, flaky checks, accessibility issues,
//                  visual changes; each against the period before
//   run history    one stacked column per run: passed, failed, could not verify
//   pass rate      day by day
//   why            the failure analysis's causes, day by day, and in total
//   where          checks by screen, browser and device; error types; how runs started
//   lists          the checks that fail most (with their recent results), accessibility issues
//                  by rule, visual changes nobody asked for, slow pages
//
// Shown on the TestNinja page (Report), in the "quality report" dashboard gadget (compact), and
// in the Confluence macro. Charts follow components/charts.jsx; text stays in text colours.
import React from 'react';
import {
  AlertTriangle, ArrowDownRight, ArrowUpRight, Repeat, Eye, Gauge, PersonStanding, Route, ShieldAlert, Timer, TrendingUp, Waypoints,
} from 'lucide-react';
import { cn, openLink, plural } from '@/lib/utils';
import { Badge, Card } from '@/components/ui/controls';
import { Donut, Legend, ResultStrip, SERIES, Sparkline, StackBars, TrendLine } from '@/components/charts';
import { CATEGORY } from '../panel/Analysis.jsx';
import { SEVERITY, SeverityMark } from '../panel/Accessibility.jsx';

// Fixed colour per cause: colour follows the entity, whatever the filter shows.
const CAUSES = [
  { key: 'app_bug', color: SERIES[0] }, { key: 'api_error', color: SERIES[1] }, { key: 'test_issue', color: SERIES[2] },
  { key: 'environment', color: SERIES[3] }, { key: 'flaky', color: SERIES[4] }, { key: 'intended_change', color: SERIES[6] },
];
const RESULT_SERIES = [
  { key: 'passed', label: 'Passed', color: 'var(--tn-success)' },
  { key: 'failed', label: 'Failed', color: 'var(--tn-danger)' },
  { key: 'couldNotVerify', label: 'Could not verify', color: 'var(--tn-warning)' },
];
const SCREEN_WORD = { desktop: 'Desktop', tablet: 'Tablet', phone: 'Phone', firefox: 'Firefox', edge: 'Edge', safari: 'Safari on iPhone', android: 'Android app', ios: 'iPhone app' };
const SCREEN_ORDER = ['desktop', 'tablet', 'phone', 'firefox', 'edge', 'safari', 'android', 'ios'];
const shortDate = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

export default function Report({ data, compact = false }) {
  if (!data.hasData) {
    return (
      <Card className="flex flex-col items-center gap-2 px-6 py-12 text-center">
        <Gauge className="size-8 text-muted" aria-hidden="true" />
        <h2 className="m-0 text-[17px] font-semibold">No test runs in the last {data.period.days} days</h2>
        <p className="m-0 max-w-[420px] text-[13px] text-muted">Run TestNinja on a work item or a pull request, and its results roll up here: pass rate, failure causes, accessibility and visual changes.</p>
      </Card>
    );
  }
  const site = (data.site || '').replace(/\/$/, '');
  const days = data.days || [];
  const t = data.tiles;
  return (
    <div className="@container flex flex-col gap-4">
      <Tiles t={t} days={days} period={data.period.days} compact={compact} />
      <div className={cn('grid gap-4', !compact && '@4xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]')}>
        <ChartCard title="Run history" note={`The last ${data.runHistory.length} runs, one column each`}>
          <StackBars label="Checks per run by result" series={RESULT_SERIES}
            bars={data.runHistory.map((r, i) => ({ key: r.id, label: `#${i + 1}`, title: `${r.key || r.suite || 'Run'}${r.pr ? `, pull request #${r.pr}` : ''}, ${new Date(r.at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}`, values: r }))}
            onPick={(b) => { const r = data.runHistory.find((x) => x.id === b.key); if (r?.key && site) openLink(null, `${site}/browse/${r.key}`); }} />
          <Legend items={RESULT_SERIES} className="mt-2" />
        </ChartCard>
        {!compact && (
          <ChartCard title="Pass rate" note="Share of checks that passed, day by day">
            <TrendLine label="Pass rate by day" unit="%" name="Pass rate" color={SERIES[0]}
              points={days.map((d) => ({ label: shortDate(d.date), title: `${shortDate(d.date)}: ${d.passed + d.failed + d.couldNotVerify} checks`, value: d.passRate }))} />
          </ChartCard>
        )}
      </div>
      {!compact && (
        <>
          <div className="grid gap-4 @4xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <Causes data={data} days={days} />
            <div className="grid gap-4">
              <A11ySummary a={data.a11y} days={days} />
              <VisualSummary v={data.visual} days={days} />
            </div>
          </div>
          <div className="grid gap-4 @3xl:grid-cols-3">
            <ChartCard title="Screens and devices" note="Checks, and where they failed">
              <Donut label="Checks by screen" totalLabel="checks"
                parts={[...data.screens].sort((a, b) => SCREEN_ORDER.indexOf(a.screen) - SCREEN_ORDER.indexOf(b.screen))
                  .map((s) => ({ label: `${SCREEN_WORD[s.screen] || s.screen}${s.failed ? `, ${s.failed} failed` : ''}`, value: s.checks, color: SERIES[SCREEN_ORDER.indexOf(s.screen) % 8] }))} />
            </ChartCard>
            <ChartCard title="Error types" note="From the failure analysis">
              {data.errorTypes.length ? (
                <Donut label="Failures by error type" totalLabel="failures"
                  parts={data.errorTypes.map((e, i) => ({ label: e.label, value: e.count, color: SERIES[i] }))} />
              ) : <Quiet>No failures were analysed in this period.</Quiet>}
            </ChartCard>
            <ChartCard title="How runs started">
              <Donut label="Runs by how they started" totalLabel="runs"
                parts={data.triggers.map((e, i) => ({ label: e.label, value: e.count, color: SERIES[i] }))} />
            </ChartCard>
          </div>
          <TopFailing items={data.topFailing} site={site} />
          <div className="grid gap-4 @3xl:grid-cols-2">
            <A11yRules a={data.a11y} />
            <div className="flex flex-col gap-4">
              <Unexplained v={data.visual} site={site} />
              <SlowPages pages={data.slowPages} />
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function ChartCard({ title, note, action, children, className }) {
  return (
    <Card className={cn('flex min-w-0 flex-col gap-3 p-4', className)}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="m-0 text-[14px] font-semibold leading-5 text-fg">{title}</h3>
          {note && <p className="m-0 text-xs leading-4 text-muted">{note}</p>}
        </div>
        {action}
      </div>
      {children}
    </Card>
  );
}

function Quiet({ children }) {
  return <p className="m-0 py-6 text-center text-[13px] text-muted">{children}</p>;
}

// ---------------------------------------------------------------- tiles

// Change against the period before: arrow, amount, and whether that is good.
function Delta({ value, previous, upIsGood = false, unit = '', period }) {
  if (value == null || previous == null) return <span className="text-xs text-muted">No earlier period</span>;
  const d = value - previous;
  if (!d) return <span className="text-xs text-muted">Same as the {period} days before</span>;
  const good = upIsGood ? d > 0 : d < 0;
  const Arrow = d > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span className="flex items-center gap-1 text-xs">
      <span className={cn('inline-flex items-center gap-0.5 font-semibold', good ? 'text-success-text' : 'text-danger-text')}>
        <Arrow className="size-3.5" aria-hidden="true" />{Math.abs(d)}{unit}
      </span>
      <span className="text-muted">vs {period} days before</span>
    </span>
  );
}

function Tile({ icon, label, value, unit, delta, spark, foot }) {
  return (
    <Card className="flex min-w-0 flex-col gap-1.5 p-4">
      <span className="flex items-center gap-1.5 text-xs font-medium text-muted [&_svg]:size-3.5">{icon}{label}</span>
      <div className="flex items-end justify-between gap-2">
        <span className="shrink-0 text-[28px] font-bold leading-8 tracking-[-0.02em] tabular-nums text-fg">{value ?? '–'}{value != null && unit}</span>
        {spark && <span className="flex min-w-0 max-w-[96px] flex-1 justify-end pb-1">{spark}</span>}
      </div>
      {delta}
      {foot}
    </Card>
  );
}

function Tiles({ t, days, period, compact }) {
  const rates = days.map((d) => d.passRate);
  const tiles = [
    <Tile key="pass" icon={<TrendingUp />} label="Pass rate" value={t.passRate.value} unit="%"
      delta={<Delta value={t.passRate.value} previous={t.passRate.previous} upIsGood unit=" pts" period={period} />}
      spark={<Sparkline values={rates.slice(-14)} domain={[0, 100]} />} />,
    <Tile key="new" icon={<AlertTriangle />} label="New failures" value={t.newFailures.value}
      delta={<Delta value={t.newFailures.value} previous={t.newFailures.previous} period={period} />} />,
    <Tile key="always" icon={<ShieldAlert />} label="Always failing" value={t.alwaysFailing.value}
      delta={<Delta value={t.alwaysFailing.value} previous={t.alwaysFailing.previous} period={period} />} />,
    <Tile key="flaky" icon={<Repeat />} label="Flaky checks" value={t.flaky.value}
      delta={<Delta value={t.flaky.value} previous={t.flaky.previous} period={period} />} />,
    <Tile key="a11y" icon={<PersonStanding />} label="Accessibility issues" value={t.a11y.value}
      delta={<Delta value={t.a11y.value} previous={t.a11y.previous} period={period} />}
      spark={<Sparkline values={days.map((d) => (d.runs ? d.a11y : null)).slice(-14)} />}
      foot={t.a11y.new ? <span className="text-xs text-fg-2"><strong className="font-semibold text-danger-text">{t.a11y.new}</strong> came in with pull requests</span> : null} />,
    <Tile key="visual" icon={<Eye />} label="Pages changed visually" value={t.visual.value}
      delta={<span className="text-xs text-fg-2">{t.visual.unexplained ? <><strong className="font-semibold text-danger-text">{t.visual.unexplained}</strong> not explained or accepted yet</> : 'All explained or accepted'}</span>} />,
  ];
  // Coverage map figures (coverage.py), when TestNinja has mapped an app in this period.
  const cov = t.coverage;
  const withCoverage = !compact && cov && cov.value != null;
  if (withCoverage) {
    tiles.push(
      <Tile key="coverage" icon={<Waypoints />} label="Interactions tested" value={cov.value} unit="%"
        delta={<Delta value={cov.value} previous={cov.previous} upIsGood unit=" pts" period={period} />}
        foot={<span className="text-xs text-muted">On the screens tests reach, from the coverage map</span>} />,
      <Tile key="screens" icon={<Route />} label="Screens reached" value={cov.reached}
        delta={<Delta value={cov.reached} previous={cov.reachedBefore} upIsGood period={period} />}
        foot={<span className="text-xs text-muted">{cov.known - cov.reached > 0 ? `${cov.known - cov.reached} known screens no test opened` : 'Every known screen'}</span>} />,
    );
  }
  const shown = compact ? [tiles[0], tiles[1], tiles[4], tiles[5]] : tiles;
  return <div className={cn('grid grid-cols-2 gap-4', compact ? '@xl:grid-cols-4' : withCoverage ? '@2xl:grid-cols-4' : '@2xl:grid-cols-3 @7xl:grid-cols-6')}>{shown}</div>;
}

// ---------------------------------------------------------------- why checks failed

function Causes({ data, days }) {
  const totals = Object.fromEntries(data.categories.map((c) => [c.category, c]));
  const series = CAUSES.map((c) => ({ key: c.key, label: CATEGORY[c.key]?.label || c.key, color: c.color }));
  const any = data.categories.some((c) => c.count);
  return (
    <ChartCard title="Why checks failed" note="TestNinja's failure analysis of every failed or unverified check, day by day">
      {any ? (
        <>
          <StackBars label="Failure causes by day" series={series}
            bars={days.map((d) => ({ key: d.date, label: shortDate(d.date), values: d.categories || {} }))} />
          <ul className="m-0 grid list-none grid-cols-2 gap-x-4 gap-y-1.5 p-0 @lg:grid-cols-3">
            {series.map((s) => {
              const c = totals[s.key] || { count: 0, previous: 0 };
              return (
                <li key={s.key} className="flex items-center justify-between gap-2 rounded-[10px] border border-line px-2.5 py-1.5 text-[13px]">
                  <span className="flex min-w-0 items-center gap-2 text-fg-2"><i className="size-2.5 shrink-0 rounded-[3px]" style={{ background: s.color }} aria-hidden="true" /><span className="truncate">{s.label}</span></span>
                  <span className="shrink-0 font-semibold tabular-nums text-fg" title={`${c.previous} in the period before`}>{c.count}</span>
                </li>
              );
            })}
          </ul>
        </>
      ) : <Quiet>No failures to analyse in this period.</Quiet>}
    </ChartCard>
  );
}

function A11ySummary({ a, days }) {
  return (
    <ChartCard title="Accessibility" note={a.standard ? `${plural(a.pages, 'page')} audited against ${a.standard}` : 'Pages audited with axe-core'}
      action={a.score != null ? <Badge tone="information">{a.score}%</Badge> : null}>
      {a.audited ? (
        <div className="flex items-end justify-between gap-3">
          <div className="flex flex-col gap-2">
            <span className="text-[28px] font-bold leading-8 tabular-nums">{a.issues}<span className="ml-1.5 text-[13px] font-normal text-muted">issues</span></span>
            <ul className="m-0 flex list-none flex-wrap gap-x-3.5 gap-y-1 p-0 text-[13px]">
              {Object.entries(SEVERITY).map(([k, s]) => (
                <li key={k} className="flex items-center gap-1.5"><SeverityMark impact={k} /><span className="font-semibold tabular-nums">{a.bySeverity[k] || 0}</span><span className="text-fg-2">{s.label}</span></li>
              ))}
            </ul>
          </div>
          <span className="flex min-w-0 max-w-[110px] flex-1 justify-end"><Sparkline values={days.map((d) => (d.runs ? d.a11y : null)).slice(-14)} width={110} height={36} /></span>
        </div>
      ) : <Quiet>No pages audited in this period.</Quiet>}
    </ChartCard>
  );
}

function VisualSummary({ v, days }) {
  return (
    <ChartCard title="Visual changes" note={`${plural(v.pages, 'page')} compared with their target branch or staging`}>
      <div className="flex items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <span className="text-[28px] font-bold leading-8 tabular-nums">{v.changed}<span className="ml-1.5 text-[13px] font-normal text-muted">pages changed</span></span>
          <span className="text-[13px] text-fg-2">{v.unexplained.length ? <><strong className="font-semibold text-danger-text">{v.unexplained.length}</strong> not explained or accepted yet</> : 'Every change explained or accepted'}</span>
        </div>
        <span className="flex min-w-0 max-w-[110px] flex-1 justify-end"><Sparkline values={days.map((d) => (d.runs ? d.visual : null)).slice(-14)} width={110} height={36} /></span>
      </div>
    </ChartCard>
  );
}

// ---------------------------------------------------------------- lists

function TopFailing({ items, site }) {
  return (
    <ChartCard title="Checks that fail most" note="Each check's results in this period, oldest first">
      {items.length ? (
        <ul className="m-0 list-none divide-y divide-line p-0">
          {items.map((x, i) => {
            const cat = CATEGORY[x.category];
            return (
              <li key={i} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 py-2.5 @2xl:grid-cols-[88px_minmax(0,1fr)_auto_auto_120px]">
                <span className="text-[13px] font-semibold">
                  {x.key && site ? <a href={`${site}/browse/${x.key}`} onClick={(e) => openLink(e, `${site}/browse/${x.key}`)}>{x.key}</a> : (x.key || x.suite || 'Suite')}
                </span>
                <span className="order-3 col-span-2 min-w-0 truncate text-[13px] text-fg-2 @2xl:order-none @2xl:col-span-1" title={x.criterion}>
                  {x.criterion}{x.screen && x.screen !== 'desktop' ? <span className="ml-1.5 text-muted">({SCREEN_WORD[x.screen] || x.screen})</span> : null}
                </span>
                <ResultStrip results={x.results} className="hidden @2xl:inline-flex" />
                <span className="text-right text-[13px] tabular-nums"><strong className="font-semibold text-danger-text">{x.failed}</strong><span className="text-muted"> of {x.runs}</span></span>
                <span className="hidden justify-end @2xl:flex">{cat ? <Badge tone={cat.tone} size="sm">{cat.label}</Badge> : <span className="text-xs text-muted">Not analysed</span>}</span>
              </li>
            );
          })}
        </ul>
      ) : <Quiet>Nothing failed in this period.</Quiet>}
    </ChartCard>
  );
}

function A11yRules({ a }) {
  return (
    <ChartCard title="Accessibility issues" note="The rules broken most, worst first">
      {a.topRules?.length ? (
        <ul className="m-0 list-none divide-y divide-line p-0">
          {a.topRules.map((r) => (
            <li key={r.id} className="flex items-center gap-3 py-2.5">
              <SeverityMark impact={r.impact} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-fg">
                  {r.helpUrl ? <a href={r.helpUrl} onClick={(e) => openLink(e, r.helpUrl)} className="text-fg">{r.help || r.id}</a> : (r.help || r.id)}
                </span>
                <span className="block text-xs text-muted">{SEVERITY[r.impact]?.label || r.impact}{r.wcag?.length ? `, WCAG ${r.wcag.join(', ')}` : ', best practice'}</span>
              </span>
              <span className="shrink-0 text-right text-xs text-muted"><strong className="text-[13px] font-semibold tabular-nums text-fg">{r.elements}</strong> elements<br />{r.pages} {r.pages === 1 ? 'page' : 'pages'}</span>
            </li>
          ))}
        </ul>
      ) : <Quiet>No accessibility issues found.</Quiet>}
    </ChartCard>
  );
}

function Unexplained({ v, site }) {
  return (
    <ChartCard title="Visual changes to look at" note="Not explained by the work item, or not reviewed by TestNinja, and not accepted yet">
      {v.unexplained.length ? (
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {v.unexplained.map((x, i) => (
            <li key={i} className="flex items-start gap-2.5 text-[13px] leading-5">
              <span className="shrink-0 whitespace-nowrap font-semibold">
                {x.key && site ? <a href={`${site}/browse/${x.key}`} onClick={(e) => openLink(e, `${site}/browse/${x.key}`)}>{x.key}</a> : x.key}
              </span>
              <span className="min-w-0 text-fg-2"><span className="font-mono text-xs text-fg">{x.path}</span> ({x.screen}): {x.what || 'Changed. TestNinja could not review it; look at it on the work item.'}</span>
            </li>
          ))}
        </ul>
      ) : <Quiet>None. Every visual change is explained or accepted.</Quiet>}
    </ChartCard>
  );
}

function SlowPages({ pages }) {
  if (!pages?.length) return null;
  return (
    <ChartCard title="Slow pages" note="Largest content shown after more than 2.5 seconds">
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {pages.map((p) => (
          <li key={p.url} className="flex items-center justify-between gap-3 text-[13px]">
            <span className="flex min-w-0 items-center gap-2"><Timer className="size-3.5 shrink-0 text-muted" aria-hidden="true" /><span className="truncate font-mono text-xs">{p.url}</span></span>
            <span className="shrink-0 font-semibold tabular-nums text-fg">{(p.lcp / 1000).toFixed(1)} s</span>
          </li>
        ))}
      </ul>
    </ChartCard>
  );
}
