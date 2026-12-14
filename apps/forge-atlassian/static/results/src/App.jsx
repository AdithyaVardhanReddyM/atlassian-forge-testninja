// TestNinja results panel on a Jira work item.
//
// Layout, top to bottom:
//   Briefing  - before the first run: what will be tested, where, on which screen.
//   Debrief   - a run: the "headband" verdict card, the recording with a chapter rail that
//               follows playback, the mission log (one step per criterion), and the evidence.
//   History   - earlier runs as compact strips.
// The panel polls the backend every 3 s while a run is queued or running.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { view, router } from '@forge/bridge';
import { cancelRun, getIssueState, getRun, startRun } from './api.js';
import RichText, { shortUrl } from './RichText.jsx';
import * as I from './icons.jsx';

const ACTIVE = ['queued', 'running'];
const STATUS = {
  passed: { label: 'Passed', tone: 'success', Icon: I.Check },
  failed: { label: 'Failed', tone: 'danger', Icon: I.Cross },
  could_not_verify: { label: 'Could not verify', tone: 'warning', Icon: I.Alert },
  not_tested: { label: 'Not tested', tone: 'neutral', Icon: I.Dash },
  overridden: { label: 'Accepted', tone: 'discovery', Icon: I.Check },
  pending: { label: 'Up next', tone: 'neutral', Icon: I.Dash },
};
const SCREENS = [
  { key: 'desktop', label: 'Desktop', Icon: I.Desktop, size: '1440 × 900' },
  { key: 'tablet', label: 'Tablet', Icon: I.Tablet, size: '820 × 1180' },
  { key: 'phone', label: 'Phone', Icon: I.Phone, size: '390 × 844' },
];

const fmtClock = (s) => {
  if (s == null) return '';
  const t = Math.max(0, Math.round(s));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
};
const fmtWhen = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  const mins = Math.round((Date.now() - d) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  if (mins < 24 * 60) return `${Math.round(mins / 60)} h ago`;
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
};
const seconds = (a, b) => (a && b ? Math.max(0, (new Date(b) - new Date(a)) / 1000) : null);
const openExternal = (e, url) => { e.preventDefault(); router.open(url).catch(() => {}); };

export default function App() {
  const [issueKey, setIssueKey] = useState(null);
  const [data, setData] = useState(null);
  const [pinned, setPinned] = useState(null); // an older run opened from history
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
    if (id === latest?.id) return setPinned(null);
    try { setPinned((await getRun(id)).run); } catch (err) { setError(err.message); }
    return null;
  };

  if (!data && !error) return <Skeleton />;
  if (!data) return <div className="tn"><Notice tone="danger" title="TestNinja could not load">{error}</Notice></div>;

  const shown = pinned || latest;
  const allRuns = [...(latest ? [latest] : []), ...(data.history || [])];
  return (
    <div className="tn">
      {error && <Notice tone="danger" title="That did not work" onClose={() => setError(null)}>{error}</Notice>}
      {pinned && (
        <div className="pinned-bar">
          <I.Clock /> Earlier run, {fmtWhen(pinned.createdAt)}
          <button className="btn-link" onClick={() => setPinned(null)}>Back to latest</button>
        </div>
      )}
      {shown
        ? <Debrief key={shown.id} run={shown} ticket={data.ticket} accounts={data.accounts || []} isLatest={!pinned} busy={busy} onRun={start} onCancel={cancel} />
        : <Briefing ticket={data.ticket} accounts={data.accounts || []} busy={busy} onRun={start} />}
      {allRuns.length > 1 && <History runs={allRuns} current={shown?.id} onOpen={openRun} />}
    </div>
  );
}

// ------------------------------------------------------------------ briefing (before a run)

function Briefing({ ticket, accounts = [], busy, onRun, compact = false, onClose, initialAccount }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(ticket.criteria.join('\n'));
  const [preview, setPreview] = useState(ticket.previewUrl || '');
  const [editPreview, setEditPreview] = useState(!ticket.previewUrl);
  const [screen, setScreen] = useState('desktop');
  const [steering, setSteering] = useState('');
  const defaultAccount = initialAccount !== undefined ? (initialAccount || 'none')
    : (accounts.find((a) => a.isDefault) || accounts[0])?.id || 'none';
  const [account, setAccount] = useState(defaultAccount);
  const criteria = editing ? draft.split('\n').map((s) => s.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean) : ticket.criteria;
  const validPreview = /^https?:\/\/\S+\.\S+/.test(preview.trim());
  const canRun = criteria.length > 0 && validPreview && !busy;

  const source = {
    section: { tone: 'ok', text: 'From the **Acceptance criteria** section' },
    gwt: { tone: 'ok', text: 'From the **Given / When / Then** scenarios' },
    all_lists: { tone: 'warn', text: 'No *Acceptance criteria* heading, so these come from the lists in the description. Check them first.' },
    none: { tone: 'warn', text: 'No acceptance criteria found. Add an **Acceptance criteria** heading with a list under it, or write them below.' },
  }[ticket.source] || { tone: 'ok', text: '' };

  return (
    <section className={`card briefing ${compact ? 'compact' : ''}`}>
      {!compact && (
        <header className="brief-head">
          <div>
            <div className="eyebrow">Ready to test</div>
            <h2 className="display">{criteria.length || 'No'} {criteria.length === 1 ? 'criterion' : 'criteria'}</h2>
          </div>
          <span className="tag neutral">Not tested yet</span>
        </header>
      )}
      {compact && (
        <header className="brief-head small">
          <div className="eyebrow">New run</div>
          {onClose && <button className="btn-link" onClick={onClose}>Close</button>}
        </header>
      )}

      <div className={`source ${source.tone}`}><RichText text={source.text} /></div>

      {!editing && criteria.length > 0 && (
        <ol className="brief-list">
          {criteria.map((c, i) => (
            <li key={i} style={{ '--i': i }}><span className="num">{i + 1}</span><RichText text={c} /></li>
          ))}
        </ol>
      )}
      {(editing || criteria.length === 0) && (
        <textarea
          className="field-input mono-ish"
          rows={Math.max(4, draft.split('\n').length + 1)}
          value={draft}
          placeholder={'One criterion per line, for example:\nA user can add a todo by pressing Enter'}
          onChange={(e) => { setDraft(e.target.value); setEditing(true); }}
          autoFocus={editing}
        />
      )}
      {criteria.length > 0 && (
        <button className="btn-link small" onClick={() => setEditing(!editing)}>
          <I.Pencil /> {editing ? 'Use the criteria from the description' : 'Adjust for this run'}
        </button>
      )}

      {ticket.outOfScope?.length > 0 && (
        <div className="oos"><I.EyeOff /><span>Skipping: {ticket.outOfScope.join(' · ')}</span></div>
      )}

      <div className="target">
        <div className="target-label">Target</div>
        {editPreview ? (
          <input className="field-input" value={preview} autoFocus={!ticket.previewUrl && !compact}
            placeholder="https://your-app-git-branch.vercel.app"
            onChange={(e) => setPreview(e.target.value)} />
        ) : (
          <div className="url-pill">
            <I.Globe />
            <a href={preview} onClick={(e) => openExternal(e, preview)}>{shortUrl(preview, 56)}</a>
            <button className="icon-btn" onClick={() => setEditPreview(true)} title="Change the preview address"><I.Pencil /></button>
          </div>
        )}
        {!ticket.previewUrl && !compact && <div className="hint">Tip: a line like <code className="rt-code">Preview: https://…</code> in the description is picked up automatically.</div>}

        <div className="target-label">Screen</div>
        <div className="segmented" role="radiogroup" aria-label="Screen size">
          {SCREENS.map(({ key, label, Icon, size }) => (
            <button key={key} role="radio" aria-checked={screen === key} className={screen === key ? 'on' : ''} onClick={() => setScreen(key)} title={size}>
              <Icon /> {label}
            </button>
          ))}
        </div>

        {accounts.length > 0 && (
          <>
            <div className="target-label">Sign in</div>
            <div className="select-wrap">
              <I.Key />
              <select className="field-input bare" value={account} onChange={(e) => setAccount(e.target.value)} aria-label="Sign in as">
                {accounts.map((a) => <option key={a.id} value={a.id}>{a.label} · {a.username}</option>)}
                <option value="none">Don’t sign in</option>
              </select>
            </div>
          </>
        )}

        <div className="target-label">Notes</div>
        <input className="field-input" value={steering} placeholder="Optional, e.g. test as a logged-out visitor" onChange={(e) => setSteering(e.target.value)} />
      </div>

      <div className="launch">
        <button
          className="btn-primary"
          disabled={!canRun}
          onClick={() => onRun({
            mode: 'run', previewUrl: preview.trim(), viewport: screen,
            steering: steering.trim() || undefined, criteria: editing ? criteria : undefined,
            testAccountId: accounts.length ? account : undefined,
          })}
        >
          {busy ? <><span className="spin" /> Starting</> : <><I.Play /> Start test run</>}
        </button>
        <span className="hint">Real browser, screen recorded. Usually 1 to 3 minutes.</span>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ debrief (a run)

function verdictOf(run) {
  if (ACTIVE.includes(run.state)) return { word: run.state === 'queued' ? 'Queued' : 'Testing', tone: 'live' };
  if (run.state === 'error') return { word: 'Run failed', tone: 'danger' };
  if (run.state === 'cancelled') return { word: 'Cancelled', tone: 'neutral' };
  const c = run.counts;
  if (c.failed) return { word: 'Needs work', tone: 'danger' };
  if (c.could_not_verify) return { word: 'Blocked', tone: 'warning' };
  if (c.passed + c.overridden > 0 && c.passed + c.overridden === run.results.length) return { word: 'All clear', tone: 'success' };
  return { word: 'Nothing tested', tone: 'neutral' };
}

function Debrief({ run, ticket, accounts, isLatest, busy, onRun, onCancel }) {
  const active = ACTIVE.includes(run.state);
  const ev = run.evidence || {};
  const verdict = verdictOf(run);
  const total = run.results.length;
  const passed = run.counts.passed + run.counts.overridden;
  const problems = run.counts.failed + run.counts.could_not_verify;
  const [showNew, setShowNew] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [playing, setPlaying] = useState(null);   // criterion position under the playhead
  const [focus, setFocus] = useState(null);       // criterion the reviewer jumped to
  const player = useRef(null);
  const rowRefs = useRef({});

  // Elapsed timer while live.
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  const elapsed = active ? seconds(run.startedAt || run.createdAt, new Date(now).toISOString())
    : seconds(run.startedAt || run.createdAt, run.finishedAt);
  const currentPos = active ? run.results.find((r) => r.status === 'pending')?.position : null;

  const jump = (r) => {
    setFocus(r.position);
    player.current?.seek(r.startedAt ?? 0);
    rowRefs.current[r.position]?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  };

  return (
    <section className="card debrief">
      <div className={`headband ${verdict.tone}`}>
        <span className="hb-dot" />
        <span className="hb-word">{verdict.word}</span>
        <span className="hb-meta">
          {elapsed != null && <><I.Clock /> {fmtClock(elapsed)}</>}
          {run.costUsd > 0 && <> · ${run.costUsd.toFixed(2)}</>}
        </span>
        <span className="hb-tails" aria-hidden="true"><i /><i /></span>
      </div>

      <div className="score-row">
        <div className="score">
          <span className={`score-num ${problems ? 'bad' : passed ? 'good' : ''}`}>{active ? total - run.counts.pending : passed}</span>
          <span className="score-den">/{total}</span>
          <div className="score-cap">{active ? 'checked' : 'passed'}</div>
        </div>
        <div className="score-body">
          <div className="pips" aria-hidden="true">
            {run.results.map((r) => (
              <button key={r.position} className={`pip ${STATUS[r.status]?.tone} ${r.position === currentPos ? 'now' : ''} ${r.position === playing ? 'playing' : ''}`}
                title={`${r.position}. ${STATUS[r.status]?.label}`} onClick={() => jump(r)} />
            ))}
          </div>
          <div className="summary"><RichText text={run.summary} /></div>
          <div className="context-line">
            <span><SceneIcon screen={run.viewport} /> {SCREENS.find((s) => s.key === run.viewport)?.label || run.viewport}</span>
            {run.previewUrl && <a href={run.previewUrl} onClick={(e) => openExternal(e, run.previewUrl)}><I.Globe /> {shortUrl(run.previewUrl, 34)}</a>}
            {run.testAccount && <span><I.Key /> {run.testAccount}</span>}
            <span>{fmtWhen(run.createdAt)}</span>
            {run.commit && <span className="mono">{run.commit.slice(0, 7)}</span>}
          </div>
        </div>
      </div>

      {isLatest && (
        <div className="actions">
          {active ? (
            <button className="btn" disabled={busy} onClick={onCancel}><I.Stop /> Stop run</button>
          ) : (
            <>
              <button className="btn-primary" disabled={busy} onClick={() => onRun({ mode: 'rerun', viewport: run.viewport })}><I.Refresh /> Re-run</button>
              {problems > 0 && <button className="btn" disabled={busy} onClick={() => onRun({ mode: 'rerun_failed', viewport: run.viewport })}>Re-run {problems} {problems === 1 ? 'problem' : 'problems'}</button>}
              <button className={`btn ghost ${showNew ? 'on' : ''}`} onClick={() => setShowNew(!showNew)}><I.Pencil /> Change setup</button>
            </>
          )}
        </div>
      )}
      {showNew && isLatest && !active && (
        <Briefing compact ticket={{ ...ticket, previewUrl: run.previewUrl }} accounts={accounts} initialAccount={run.testAccountId} busy={busy} onClose={() => setShowNew(false)}
          onRun={(p) => { setShowNew(false); onRun(p); }} />
      )}

      {run.error && <Notice tone="danger" title="The run stopped">{run.error}</Notice>}
      {ev.agentNotes && <Notice tone="warning" title="Note">{ev.agentNotes}</Notice>}

      {ev.recordingUrl && (
        <Recording ref={player} ev={ev} results={run.results} focus={focus}
          onPlaying={setPlaying} onPick={(r) => jump(r)} />
      )}

      <ol className="log">
        {run.results.map((r) => (
          <Step key={r.position} r={r} live={active} now={r.position === currentPos}
            playing={r.position === playing} focused={r.position === focus}
            refFn={(el) => { rowRefs.current[r.position] = el; }}
            onJump={ev.recordingUrl && r.startedAt != null ? () => jump(r) : null} />
        ))}
      </ol>

      {!active && <Evidence ev={ev} />}
    </section>
  );
}

function SceneIcon({ screen }) {
  const Icon = SCREENS.find((s) => s.key === screen)?.Icon || I.Desktop;
  return <Icon />;
}

// The recording, plus a chapter rail that follows playback and lets you jump between criteria.
const Recording = React.forwardRef(function Recording({ ev, results, onPlaying, onPick }, ref) {
  const video = useRef(null);
  const [t, setT] = useState(0);
  const dur = ev.recordingSeconds || video.current?.duration || 0;
  const chapters = useMemo(() => results.filter((r) => r.startedAt != null && r.judgedAt != null), [results]);
  const firstProblem = chapters.find((r) => ['failed', 'could_not_verify'].includes(r.status));

  React.useImperativeHandle(ref, () => ({
    seek: (s) => {
      if (!video.current) return;
      video.current.currentTime = s;
      video.current.play().catch(() => {});
    },
  }));

  // Keyboard: n / p move between criteria.
  useEffect(() => {
    const onKey = (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName) || !chapters.length) return;
      const idx = chapters.findIndex((c) => t >= c.startedAt && t < c.judgedAt + 0.5);
      if (e.key === 'n') onPick(chapters[Math.min(chapters.length - 1, idx + 1)]);
      if (e.key === 'p') onPick(chapters[Math.max(0, idx - 1)]);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const onTime = () => {
    const now = video.current.currentTime;
    setT(now);
    const c = chapters.find((r) => now >= r.startedAt && now <= r.judgedAt + 0.5);
    onPlaying(c && !video.current.paused ? c.position : null);
  };

  return (
    <figure className="recording">
      <div className="screen">
        <video ref={video} src={ev.recordingUrl} controls preload="metadata" playsInline
          onTimeUpdate={onTime} onPause={() => onPlaying(null)} onPlay={onTime}
          onLoadedMetadata={() => { if (firstProblem && video.current) video.current.currentTime = firstProblem.startedAt; }} />
      </div>
      {dur > 0 && chapters.length > 0 && (
        <div className="rail" role="group" aria-label="Chapters, one per criterion">
          {chapters.map((c) => (
            <button key={c.position} className={`seg ${STATUS[c.status]?.tone}`}
              style={{ left: `${(100 * c.startedAt) / dur}%`, width: `${Math.max(1.5, (100 * (c.judgedAt - c.startedAt)) / dur)}%` }}
              title={`${c.position}. ${STATUS[c.status]?.label}, ${fmtClock(c.startedAt)}`} onClick={() => onPick(c)}>
              <span>{c.position}</span>
            </button>
          ))}
          <span className="playhead" style={{ left: `${Math.min(100, (100 * t) / dur)}%` }} />
        </div>
      )}
      <figcaption className="hint">
        {firstProblem ? <>Starts at criterion {firstProblem.position}, the first problem. </> : null}
        Press <kbd>n</kbd> / <kbd>p</kbd> to step through criteria.
      </figcaption>
    </figure>
  );
});

function Step({ r, live, now, playing, focused, onJump, refFn }) {
  const s = STATUS[r.status] || STATUS.pending;
  const problem = r.status === 'failed' || r.status === 'could_not_verify';
  const pending = r.status === 'pending';
  const [open, setOpen] = useState(problem);
  useEffect(() => { if (problem) setOpen(true); }, [problem]);
  const state = pending ? (live && now ? 'now' : 'queued') : s.tone;
  const Icon = s.Icon;

  return (
    <li ref={refFn} className={`step ${state} ${playing ? 'playing' : ''} ${focused ? 'focused' : ''}`}>
      <div className="node">{pending ? (now && live ? <span className="pulse" /> : <span className="num">{r.position}</span>) : <Icon />}</div>
      <div className="step-body">
        <button className="step-head" onClick={() => !pending && setOpen(!open)} aria-expanded={open} disabled={pending}>
          <span className="step-title"><RichText text={r.criterion} /></span>
          <span className={`tag ${pending ? (now && live ? 'live' : 'neutral') : s.tone}`}>
            {pending ? (now && live ? 'Testing now' : live ? 'Up next' : s.label) : s.label}
          </span>
        </button>
        {(onJump || playing || r.attempts > 1) && !pending && (
          <div className="step-meta">
            {onJump && <button className="chip" onClick={onJump}><I.Play /> {fmtClock(r.startedAt)}</button>}
            {playing && <span className="chip live">Playing</span>}
            {r.attempts > 1 && <span className="chip">Checked {r.attempts}×</span>}
          </div>
        )}
        {open && !pending && (
          <div className="findings">
            {r.expected && (
              <div className="finding expected">
                <div className="f-label">Expected</div>
                <RichText text={r.expected} />
              </div>
            )}
            <div className={`finding observed ${s.tone}`}>
              <div className="f-label">{r.status === 'could_not_verify' ? 'Blocked by' : 'Observed'}</div>
              <RichText text={r.status === 'could_not_verify' ? (r.blocker || r.observed) : r.observed} />
            </div>
            {r.overrideReason && (
              <div className="finding"><div className="f-label">Accepted because</div><RichText text={r.overrideReason} /></div>
            )}
            {r.screenshotUrl && (
              <a className="shot" href={r.screenshotUrl} onClick={(e) => openExternal(e, r.screenshotUrl)} title="Open full size">
                <img src={r.screenshotUrl} alt={`The page when criterion ${r.position} was judged`} loading="lazy" />
              </a>
            )}
          </div>
        )}
      </div>
    </li>
  );
}

function Evidence({ ev }) {
  const errors = ev.consoleErrors || [];
  const requests = ev.failedRequests || [];
  const notTested = ev.notTested || [];
  const tabs = [
    { key: 'console', label: 'Console', Icon: I.Terminal, count: errors.length },
    { key: 'network', label: 'Network', Icon: I.Globe, count: requests.length },
    ...(notTested.length ? [{ key: 'skipped', label: 'Not tested', Icon: I.EyeOff, count: notTested.length, neutral: true }] : []),
    ...(ev.contactSheetUrl ? [{ key: 'frames', label: 'Frames', Icon: I.Frames }] : []),
  ];
  const [tab, setTab] = useState(null);
  if (!ev.recordingUrl && !errors.length && !requests.length && !notTested.length) return null;
  return (
    <div className="evidence">
      <div className="ev-tabs" role="tablist">
        {tabs.map(({ key, label, Icon, count, neutral }) => (
          <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'on' : ''} onClick={() => setTab(tab === key ? null : key)}>
            <Icon /> {label}
            {count !== undefined && <span className={`count ${count === 0 ? 'clean' : neutral ? '' : 'bad'}`}>{count === 0 ? <I.Check /> : count}</span>}
          </button>
        ))}
      </div>
      {tab === 'console' && (errors.length ? (
        <ul className="ev-list mono">{errors.map((e, i) => <li key={i}><span className="ev-kind">{e.kind === 'uncaught' ? 'Uncaught' : 'Error'}</span>{e.text}</li>)}</ul>
      ) : <div className="ev-clean"><I.Check /> No errors in the browser console during the run.</div>)}
      {tab === 'network' && (requests.length ? (
        <ul className="ev-list mono">{requests.map((q, i) => <li key={i}><span className="ev-kind">{q.status}</span>{q.method} {shortUrl(q.url, 80)}</li>)}</ul>
      ) : <div className="ev-clean"><I.Check /> Every request the page made succeeded.</div>)}
      {tab === 'skipped' && (
        <ul className="ev-list">{notTested.map((n, i) => <li key={i}><RichText text={`**${n.what}** — ${n.why}`} /></li>)}</ul>
      )}
      {tab === 'frames' && (
        <a href={ev.contactSheetUrl} onClick={(e) => openExternal(e, ev.contactSheetUrl)}>
          <img className="frames" src={ev.contactSheetUrl} alt="Every visual change during the run" loading="lazy" />
        </a>
      )}
    </div>
  );
}

function History({ runs, current, onOpen }) {
  return (
    <section className="history">
      <div className="eyebrow">Run history</div>
      <ul>
        {runs.map((r) => (
          <li key={r.id}>
            <button className={`hist ${r.id === current ? 'on' : ''}`} onClick={() => onOpen(r.id)}>
              <span className="hist-strip">
                {['passed', 'overridden', 'failed', 'could_not_verify', 'not_tested', 'pending'].flatMap((k) =>
                  Array.from({ length: r.counts?.[k] || 0 }, (_, i) => <i key={`${k}${i}`} className={STATUS[k].tone} />))}
              </span>
              <span className="hist-line">{r.statusLine}</span>
              <span className="hist-when">{fmtWhen(r.createdAt)}{r.trigger !== 'run' ? ` · ${r.trigger.replace('_', ' ')}` : ''}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Notice({ tone, title, children, onClose }) {
  return (
    <div className={`notice ${tone}`} role="alert">
      <div className="notice-head"><strong>{title}</strong>{onClose && <button className="btn-link small" onClick={onClose}>Dismiss</button>}</div>
      <RichText text={typeof children === 'string' ? children : String(children ?? '')} />
    </div>
  );
}

function Skeleton() {
  return (
    <div className="tn">
      <div className="skeleton">
        <div className="sk sk-band" />
        <div className="sk sk-line w60" />
        <div className="sk sk-line w90" />
        <div className="sk sk-line w75" />
      </div>
    </div>
  );
}
