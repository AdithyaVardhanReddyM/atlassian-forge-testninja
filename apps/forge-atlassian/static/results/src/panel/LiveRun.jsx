// Watching a run while it happens: the tester's steps on the left (actions in words, what it
// says, API calls and checks, each result), the screen on the right. The screen is a page the
// TestNinja service serves (framed here); it shows the browser as a live stream and phones as a
// picture every few seconds. "Open full screen" opens the same page on its own, where it also
// turns into the recording once the run is over.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle, ArrowLeftRight, Bookmark, CircleCheck, CircleX, Earth, FilePlus2, FileText, Flag, Maximize2, MessageSquare, Monitor, MousePointerClick,
} from 'lucide-react';
import { getLive } from '../api.js';
import { Button } from '@/components/ui/button';
import { Card, Switch } from '@/components/ui/controls';
import { StatusMark, STATUS } from '@/components/kit';
import { clock, cn, openLink } from '@/lib/utils';

const PHONE_SCREENS = ['android', 'ios', 'safari'];

export const STEP_ICON = {
  action: MousePointerClick, say: MessageSquare, api: ArrowLeftRight, value: Bookmark, result: Flag,
  screen: Monitor, page: FileText, proposal: FilePlus2, mismatch: AlertTriangle, place: Earth,
};

export function StepIcon({ step, className }) {
  const Icon = step.kind === 'check' ? (step.ok === false ? CircleX : CircleCheck) : (STEP_ICON[step.kind] || MousePointerClick);
  return <Icon className={cn('size-3.5 shrink-0', step.ok === false ? 'text-danger-text' : step.ok === true ? 'text-success-text' : 'text-faint', className)} aria-hidden="true" />;
}

// Steps grouped under the criterion they belong to (steps before the first criterion, such as
// opening the page, sit at the top). A run on several screens checks every criterion on each, so
// each screen's criteria get a heading (`screenOf` gives a screen's label and icon) and keep the
// criterion's own number.
export function StepList({ steps, results, current, onSeek, className, follow = false, live = false, screenOf }) {
  const list = useRef(null);
  const groups = useMemo(() => {
    // Steps of a criterion this list does not show (an exploring run has none) go at the top.
    const known = new Set(results.map((r) => r.position));
    const by = new Map();
    for (const s of steps) {
      const k = known.has(s.position) ? s.position : 0;
      if (!by.has(k)) by.set(k, []);
      by.get(k).push(s);
    }
    return by;
  }, [steps, results]);
  useEffect(() => {
    if (follow && list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [steps.length, follow]);
  const title = (r) => r.title || (r.criterion || '').split('\n')[0];
  // A run on several screens or from several places heads each one's criteria ("desktop@de").
  const slot = (r) => r.slot || r.screen;
  const several = !!screenOf && new Set(results.map(slot)).size > 1;
  const opening = groups.get(0)?.length > 0;
  const heading = (r, i) => {
    if (!several || (i > 0 && slot(results[i - 1]) === slot(r))) return null;
    const { label, Icon } = screenOf(slot(r));
    return (
      <div key={`screen-${slot(r)}`} className={cn('flex items-center gap-2 px-1 pb-1 text-xs font-semibold text-muted', i > 0 || opening ? 'border-t border-line pt-3' : 'pt-1')}>
        {Icon && <Icon className="size-3.5 shrink-0" />}{label}
      </div>
    );
  };
  return (
    <div ref={list} className={cn('flex flex-col overflow-auto', className)}>
      {groups.get(0)?.length > 0 && (
        <div className="flex flex-col gap-0.5 px-1 pb-2">
          {groups.get(0).map((s) => <Step key={s.seq} s={s} onSeek={onSeek} />)}
        </div>
      )}
      {results.map((r, i) => {
        const mine = groups.get(r.position) || [];
        const now = live && r.position === current;
        // The first criterion under a heading (or at the top) has no line above it.
        const top = !!heading(r, i) || (i === 0 && !opening);
        const line = top ? '' : 'border-t border-line';
        const label = <>{r.number ?? r.position}. {title(r)}</>;
        if (!mine.length && !now && live && r.status === 'pending') {
          return (
            <React.Fragment key={r.position}>
              {heading(r, i)}
              <div className={cn('flex items-start gap-2.5 px-1 py-2 text-[13px] leading-5 text-muted', line)}>
                <StatusMark tone="empty" size={18} className="mt-px" /><span className="line-clamp-1 min-w-0">{label}</span>
              </div>
            </React.Fragment>
          );
        }
        return (
          <React.Fragment key={r.position}>
            {heading(r, i)}
            <div className={cn('px-1 py-2', line)}>
              <div className="mb-1 flex items-start gap-2.5 text-[13px] font-semibold leading-5">
                {now
                  ? <span className="mt-px flex size-[18px] shrink-0 items-center justify-center rounded-full border-2 border-accent border-t-transparent motion-safe:animate-spin" aria-hidden="true" />
                  : <StatusMark tone={r.status === 'pending' ? 'empty' : STATUS[r.status]?.tone} size={18} className="mt-px" />}
                <span className="min-w-0">{label}</span>
              </div>
              <div className="flex flex-col gap-0.5">
                {mine.map((s) => <Step key={s.seq} s={s} onSeek={onSeek} />)}
              </div>
            </div>
          </React.Fragment>
        );
      })}
    </div>
  );
}

function Step({ s, onSeek }) {
  const seekable = onSeek && s.at != null && s.kind !== 'screen';
  const Tag = seekable ? 'button' : 'div';
  return (
    <Tag type={seekable ? 'button' : undefined} onClick={seekable ? () => onSeek(s) : undefined}
      className={cn('flex w-full items-start gap-2 rounded-md border-0 bg-transparent py-[3px] pl-[26px] pr-1 text-left text-[13px] leading-5',
        seekable && 'cursor-pointer hover:bg-muted-bg',
        s.kind === 'say' && 'italic text-fg', s.kind === 'screen' && 'pl-0 text-xs font-semibold text-muted',
        s.kind === 'result' && 'font-semibold text-fg', s.ok === false && s.kind !== 'result' ? 'text-danger-text' : s.kind === 'action' ? 'text-fg-2' : '')}>
      {s.kind !== 'screen' && <span className="w-9 shrink-0 pt-px font-mono text-[11px] text-faint">{s.at != null ? clock(s.at) : ''}</span>}
      {s.kind !== 'screen' && <StepIcon step={s} className="mt-[3px]" />}
      <span className="min-w-0 break-words">{s.text}</span>
    </Tag>
  );
}

export default function LiveRun({ run, screenOf }) {
  const [steps, setSteps] = useState([]);
  const [info, setInfo] = useState(null);
  const [follow, setFollow] = useState(true);
  const after = useRef(0);
  useEffect(() => {
    let live = true;
    let timer;
    const tick = async () => {
      try {
        const res = await getLive(run.id, after.current);
        if (!live) return;
        if (res.steps?.length) {
          after.current = res.steps[res.steps.length - 1].seq;
          setSteps((cur) => [...cur, ...res.steps]);
        }
        setInfo({ screenUrl: res.screenUrl, liveUrl: res.liveUrl, screens: res.screens || [] });
      } catch { /* the next tick tries again */ }
      if (live) timer = setTimeout(tick, 2000);
    };
    tick();
    return () => { live = false; clearTimeout(timer); };
  }, [run.id]);
  const current = run.results.find((r) => r.status === 'pending')?.position;
  const last = steps[steps.length - 1];
  const phonesOnly = (run.screens || []).length > 0 && run.screens.every((s) => PHONE_SCREENS.includes(String(s).split('@')[0]));
  const allChecked = run.results.length > 0 && run.results.every((r) => r.status !== 'pending');
  const starting = phonesOnly ? 'Starting the phones…' : 'Starting the browser…';
  const status = allChecked ? 'Every criterion is checked. Saving the recordings…' : last ? last.text : starting;

  return (
    <Card className="overflow-hidden shadow-card">
      {/* One row from @lg; below that the latest step takes its own line under Live and the controls. */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line px-4 py-3 @lg:flex-nowrap @md:px-5">
        <span className="inline-flex h-6 shrink-0 items-center rounded-full border border-accent-ring px-2.5 text-xs font-semibold text-accent-text">Live</span>
        <span className="order-last w-full min-w-0 truncate text-[13px] text-fg-2 @lg:order-none @lg:w-auto @lg:flex-1" title={status}>{status}</span>
        <div className="ml-auto flex shrink-0 items-center gap-3 @lg:ml-0">
          <label className="flex cursor-pointer items-center gap-2 whitespace-nowrap text-[13px] text-fg-2">
            <Switch checked={follow} onCheckedChange={setFollow} />Follow the steps
          </label>
          {info?.liveUrl && (
            <Button size="sm" onClick={(e) => openLink(e, info.liveUrl)} aria-label="Open full screen" title="Open full screen" className="@max-md:w-8 @max-md:px-0">
              <Maximize2 aria-hidden="true" /><span className="hidden @md:inline">Open full screen</span>
            </Button>
          )}
        </div>
      </div>
      <div className="grid @3xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <StepList steps={steps} results={run.results} current={current} follow={follow} live screenOf={screenOf}
          className="max-h-[300px] px-4 py-3 @3xl:max-h-[440px] @3xl:border-r @3xl:border-line" />
        {/* The screen page brings its own tabs, address bar and footer, so it sits here unframed. */}
        <div className="min-w-0 border-t border-line @3xl:border-t-0">
          {info?.screenUrl
            ? <iframe src={info.screenUrl} title="Live view of the screen TestNinja is testing"
              className={cn('block w-full border-0 bg-surface', phonesOnly ? 'h-[560px]' : 'aspect-[4/3]')} />
            : <div className={cn('flex items-center justify-center bg-sunken text-[13px] text-muted', phonesOnly ? 'h-[560px]' : 'aspect-[4/3]')}>{starting}</div>}
        </div>
      </div>
    </Card>
  );
}
