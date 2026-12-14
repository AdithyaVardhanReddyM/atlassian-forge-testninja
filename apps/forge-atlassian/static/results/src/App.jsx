// TestNinja results panel on a Jira work item.
//
// Three states: nothing run yet (shows what would be tested), a run in progress (criteria fill
// in live), and a finished run (summary, recording chaptered by criterion, evidence, history).
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { view, router } from '@forge/bridge';
import { cancelRun, getIssueState, getRun, startRun } from './api.js';

const ACTIVE = ['queued', 'running'];
const STATUS = {
  passed: { label: 'Passed', tone: 'success', icon: '✓' },
  failed: { label: 'Failed', tone: 'danger', icon: '✕' },
  could_not_verify: { label: 'Could not verify', tone: 'warning', icon: '!' },
  not_tested: { label: 'Not tested', tone: 'neutral', icon: '–' },
  overridden: { label: 'Accepted', tone: 'discovery', icon: '✓' },
  pending: { label: 'Waiting', tone: 'neutral', icon: '·' },
};
const VIEWPORTS = { desktop: 'Desktop', tablet: 'Tablet', phone: 'Phone' };

const fmtTime = (s) => {
  if (s == null) return '';
  const t = Math.max(0, Math.round(s));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
};
const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString(undefined, {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
const duration = (a, b) => {
  if (!a || !b) return '';
  const s = Math.round((new Date(b) - new Date(a)) / 1000);
  return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`;
};

export default function App() {
  const [issueKey, setIssueKey] = useState(null);
  const [data, setData] = useState(null);       // issue-state response
  const [viewRun, setViewRun] = useState(null); // an older run picked from history
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (key) => {
    try {
      const next = await getIssueState(key);
      setData(next);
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

  const run = data?.latestRun;
  const active = run && ACTIVE.includes(run.state);

  // Live progress: poll while a run is queued or running.
  useEffect(() => {
    if (!active || !issueKey) return undefined;
    const id = setInterval(() => load(issueKey), 3000);
    return () => clearInterval(id);
  }, [active, issueKey, load]);

  const start = async (payload) => {
    setBusy(true);
    setViewRun(null);
    try {
      const res = await startRun({ issueKey, ...payload });
      setData((d) => ({ ...d, latestRun: res.run }));
      setError(null);
      await load(issueKey);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    setBusy(true);
    try {
      await cancelRun(run.id);
      await load(issueKey);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const openHistory = async (id) => {
    try {
      setViewRun((await getRun(id)).run);
    } catch (err) {
      setError(err.message);
    }
  };

  if (!data && !error) {
    return <div className="tn loading"><span className="spinner" /> Loading TestNinja…</div>;
  }
  if (!data) {
    return <div className="tn"><Banner tone="danger" title="TestNinja could not load">{error}</Banner></div>;
  }

  const shown = viewRun || run;
  return (
    <div className="tn">
      {error && <Banner tone="danger" title="Something went wrong" onClose={() => setError(null)}>{error}</Banner>}
      {viewRun && (
        <div className="viewing-old">
          Viewing an earlier run from {fmtDate(viewRun.createdAt)}.{' '}
          <button className="link" onClick={() => setViewRun(null)}>Back to latest</button>
        </div>
      )}
      {!shown && <ReadyView ticket={data.ticket} onRun={start} busy={busy} />}
      {shown && (
        <RunView
          run={shown}
          ticket={data.ticket}
          isLatest={!viewRun}
          busy={busy}
          onRun={start}
          onCancel={cancel}
        />
      )}
      {data.history?.length > 0 && (
        <History runs={[...(run ? [run] : []), ...data.history]} current={shown?.id} onOpen={(id) => (id === run?.id ? setViewRun(null) : openHistory(id))} />
      )}
    </div>
  );
}

// ------------------------------------------------------------------ before the first run

function ReadyView({ ticket, onRun, busy, initialOpen = true }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(ticket.criteria.join('\n'));
  const [preview, setPreview] = useState(ticket.previewUrl || '');
  const [viewport, setViewport] = useState('desktop');
  const [steering, setSteering] = useState('');
  const criteria = editing ? text.split('\n').map((s) => s.trim()).filter(Boolean) : ticket.criteria;
  const canRun = criteria.length > 0 && /^https?:\/\//.test(preview.trim()) && !busy;

  const sourceNote = {
    section: 'Read from the Acceptance criteria section of the description.',
    gwt: 'Read from the Given / When / Then scenarios in the description.',
    all_lists: 'No "Acceptance criteria" heading found, so these come from the lists in the description. Check them before running.',
    none: 'No acceptance criteria found. Add an "Acceptance criteria" heading with a list under it, or type them here.',
  }[ticket.source];

  return (
    <section className="card">
      <div className="row space">
        <h3>Ready to test</h3>
        <span className="lozenge neutral">Not tested</span>
      </div>
      <p className={`muted ${ticket.guessed || ticket.source === 'none' ? 'warn-text' : ''}`}>{sourceNote}</p>

      {!editing && criteria.length > 0 && (
        <ol className="criteria-plain">
          {criteria.map((c, i) => <li key={i}>{c}</li>)}
        </ol>
      )}
      {(editing || criteria.length === 0) && (
        <textarea
          className="input"
          rows={Math.max(4, text.split('\n').length + 1)}
          value={text}
          placeholder="One criterion per line"
          onChange={(e) => { setText(e.target.value); setEditing(true); }}
        />
      )}
      {criteria.length > 0 && (
        <button className="link small" onClick={() => setEditing(!editing)}>
          {editing ? 'Use the criteria from the description' : 'Edit criteria for this run'}
        </button>
      )}

      {ticket.outOfScope?.length > 0 && (
        <p className="muted small">Out of scope, will not be tested: {ticket.outOfScope.join('; ')}</p>
      )}

      <label className="field">
        <span>Preview address</span>
        <input className="input" value={preview} placeholder="https://your-app-git-branch.vercel.app" onChange={(e) => setPreview(e.target.value)} />
        {!ticket.previewUrl && <small className="muted">Tip: add a line "Preview: https://…" to the description and TestNinja picks it up.</small>}
      </label>

      <div className="row gap wrap">
        <label className="field inline">
          <span>Screen</span>
          <select className="input" value={viewport} onChange={(e) => setViewport(e.target.value)}>
            {Object.entries(VIEWPORTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="field grow">
          <span>Extra instructions (optional)</span>
          <input className="input" value={steering} placeholder="For example: test as a logged-out visitor" onChange={(e) => setSteering(e.target.value)} />
        </label>
      </div>

      <div className="row gap">
        <button
          className="button primary"
          disabled={!canRun}
          onClick={() => onRun({
            mode: 'run', previewUrl: preview.trim(), viewport,
            steering: steering.trim() || undefined,
            criteria: editing ? criteria : undefined,
          })}
        >
          {busy ? 'Starting…' : `Test ${criteria.length} ${criteria.length === 1 ? 'criterion' : 'criteria'}`}
        </button>
        <span className="muted small">Runs in a real browser and records the screen. Usually 1–3 minutes.</span>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ a run

function RunView({ run, ticket, isLatest, busy, onRun, onCancel }) {
  const active = ACTIVE.includes(run.state);
  const videoRef = useRef(null);
  const [selected, setSelected] = useState(null);
  const [showNew, setShowNew] = useState(false);
  const ev = run.evidence || {};
  const hasFailures = run.counts.failed + run.counts.could_not_verify > 0;
  const chapters = run.results.filter((r) => r.judgedAt != null);

  const firstProblem = useMemo(
    () => run.results.find((r) => ['failed', 'could_not_verify'].includes(r.status) && r.startedAt != null),
    [run.results],
  );

  const seek = (result, play = true) => {
    setSelected(result.position);
    const v = videoRef.current;
    if (!v || result.startedAt == null) return;
    v.currentTime = result.startedAt;
    if (play) v.play().catch(() => {});
  };

  // Keyboard: n / p (or j / k) move between criteria in the recording.
  useEffect(() => {
    const onKey = (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
      if (!chapters.length) return;
      const idx = chapters.findIndex((c) => c.position === selected);
      if (e.key === 'n' || e.key === 'j') seek(chapters[Math.min(chapters.length - 1, idx + 1)]);
      if (e.key === 'p' || e.key === 'k') seek(chapters[Math.max(0, idx - 1)]);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const overall = active ? 'running'
    : run.state === 'error' ? 'error'
      : run.state === 'cancelled' ? 'cancelled'
        : run.counts.failed ? 'failed'
          : run.counts.could_not_verify ? 'warning'
            : (run.counts.passed + run.counts.overridden) > 0 ? 'passed' : 'neutral';
  const tone = { running: 'information', error: 'danger', cancelled: 'neutral', failed: 'danger', warning: 'warning', passed: 'success', neutral: 'neutral' }[overall];

  return (
    <section className="card">
      <div className="row space wrap">
        <div className="row gap">
          <span className={`lozenge ${tone}`}>{active && <span className="spinner tiny" />} {run.statusLine}</span>
          <span className="muted small">{fmtDate(run.createdAt)} · {VIEWPORTS[run.viewport] || run.viewport}</span>
        </div>
        {isLatest && (
          <div className="row gap">
            {active ? (
              <button className="button" disabled={busy} onClick={onCancel}>Cancel run</button>
            ) : (
              <>
                {hasFailures && <button className="button" disabled={busy} onClick={() => onRun({ mode: 'rerun_failed', viewport: run.viewport })}>Re-run failed</button>}
                <button className="button primary" disabled={busy} onClick={() => onRun({ mode: 'rerun', viewport: run.viewport })}>Re-run</button>
                <button className="button subtle" onClick={() => setShowNew(!showNew)} title="Change criteria, preview or screen">⋯</button>
              </>
            )}
          </div>
        )}
      </div>

      <p className="summary">{run.summary}</p>
      {run.error && <Banner tone="danger" title="The run did not finish">{run.error}</Banner>}
      {ev.agentNotes && <p className="muted small">{ev.agentNotes}</p>}

      {showNew && isLatest && !active && (
        <div className="nested"><ReadyView ticket={{ ...ticket, previewUrl: run.previewUrl }} onRun={(p) => { setShowNew(false); onRun(p); }} busy={busy} /></div>
      )}

      {ev.recordingUrl && (
        <div className="recording">
          <video
            ref={videoRef}
            src={ev.recordingUrl}
            controls
            preload="metadata"
            onLoadedMetadata={() => {
              if (firstProblem && videoRef.current) {
                videoRef.current.currentTime = firstProblem.startedAt;
                setSelected(firstProblem.position);
              }
            }}
          />
          {chapters.length > 0 && ev.recordingSeconds > 0 && (
            <div className="chapters" aria-label="Chapters">
              {chapters.map((c) => (
                <button
                  key={c.position}
                  className={`chapter ${STATUS[c.status]?.tone} ${selected === c.position ? 'selected' : ''}`}
                  style={{ left: `${(100 * (c.startedAt || 0)) / ev.recordingSeconds}%`, width: `${Math.max(2, (100 * ((c.judgedAt || 0) - (c.startedAt || 0))) / ev.recordingSeconds)}%` }}
                  title={`${c.position}. ${c.criterion}`}
                  onClick={() => seek(c)}
                />
              ))}
            </div>
          )}
          <p className="muted small">
            {firstProblem ? `Opens at the first problem (criterion ${firstProblem.position}). ` : ''}
            Press n and p to move between criteria.
          </p>
        </div>
      )}

      <ol className="results">
        {run.results.map((r) => (
          <ResultRow key={r.position} r={r} active={active} selected={selected === r.position} onSeek={ev.recordingUrl ? () => seek(r) : null} />
        ))}
      </ol>

      {!active && <Evidence ev={ev} />}

      <p className="muted small context">
        {run.previewUrl && <>Tested <a href={run.previewUrl} onClick={(e) => { e.preventDefault(); router.open(run.previewUrl); }}>{shortUrl(run.previewUrl)}</a></>}
        {run.finishedAt && <> · took {duration(run.startedAt || run.createdAt, run.finishedAt)}</>}
        {run.browserActions > 0 && <> · {run.browserActions} browser actions</>}
        {run.costUsd > 0 && <> · ${run.costUsd.toFixed(2)}</>}
        {run.commit && <> · commit {run.commit.slice(0, 7)}</>}
      </p>
    </section>
  );
}

function ResultRow({ r, active, selected, onSeek }) {
  const s = STATUS[r.status] || STATUS.pending;
  const problem = r.status === 'failed' || r.status === 'could_not_verify';
  const [open, setOpen] = useState(problem);
  // Rows mount while the run is still pending; open a problem as soon as it is judged.
  useEffect(() => { if (problem) setOpen(true); }, [problem]);
  const waiting = r.status === 'pending';
  return (
    <li className={`result ${s.tone} ${selected ? 'selected' : ''}`}>
      <div className="row space top">
        <button className="result-head" onClick={() => setOpen(!open)} aria-expanded={open}>
          <span className={`badge ${s.tone}`}>{waiting && active ? <span className="spinner tiny" /> : s.icon}</span>
          <span className="criterion"><b>{r.position}.</b> {r.criterion}</span>
        </button>
        <div className="row gap nowrap">
          <span className={`lozenge ${s.tone}`}>{waiting && active ? 'Testing…' : s.label}</span>
          {onSeek && r.startedAt != null && <button className="link small" onClick={onSeek}>▶ {fmtTime(r.startedAt)}</button>}
        </div>
      </div>
      {open && !waiting && (
        <div className="detail">
          {r.expected && <p><span className="k">Expected</span> {r.expected}</p>}
          {r.status === 'could_not_verify'
            ? <p><span className="k">Blocked by</span> {r.blocker || r.observed}</p>
            : r.observed && <p><span className="k">Observed</span> {r.observed}</p>}
          {r.overrideReason && <p><span className="k">Accepted because</span> {r.overrideReason}</p>}
          {r.attempts > 1 && <p className="muted small">Checked {r.attempts} times; this is the last result.</p>}
          {r.screenshotUrl && (
            <a href={r.screenshotUrl} onClick={(e) => { e.preventDefault(); router.open(r.screenshotUrl); }}>
              <img className="shot" src={r.screenshotUrl} alt={`Screen when criterion ${r.position} was judged`} />
            </a>
          )}
        </div>
      )}
    </li>
  );
}

function Evidence({ ev }) {
  const errors = ev.consoleErrors || [];
  const requests = ev.failedRequests || [];
  const notTested = ev.notTested || [];
  if (!errors.length && !requests.length && !notTested.length && !ev.contactSheetUrl) return null;
  return (
    <div className="evidence">
      <Collapsible title={`Browser errors (${errors.length})`} empty="No errors in the browser console.">
        {errors.length > 0 && <ul className="mono">{errors.map((e, i) => <li key={i}><span className="k">{e.kind}</span> {e.text}</li>)}</ul>}
      </Collapsible>
      <Collapsible title={`Failed requests (${requests.length})`} empty="Every request succeeded.">
        {requests.length > 0 && <ul className="mono">{requests.map((q, i) => <li key={i}><span className="k">{q.status}</span> {q.method} {shortUrl(q.url, 90)}</li>)}</ul>}
      </Collapsible>
      {notTested.length > 0 && (
        <Collapsible title={`Not tested (${notTested.length})`} defaultOpen>
          <ul>{notTested.map((n, i) => <li key={i}><b>{n.what}</b>: {n.why}</li>)}</ul>
        </Collapsible>
      )}
      {ev.contactSheetUrl && (
        <Collapsible title="Every screen change">
          <img className="sheet" src={ev.contactSheetUrl} alt="Contact sheet of every visual change during the run" />
        </Collapsible>
      )}
    </div>
  );
}

function History({ runs, current, onOpen }) {
  return (
    <section className="history">
      <h4>Run history</h4>
      <ul>
        {runs.map((r) => (
          <li key={r.id} className={r.id === current ? 'current' : ''}>
            <button className="link" onClick={() => onOpen(r.id)}>{fmtDate(r.createdAt)}</button>
            <span className="muted small"> · {r.statusLine}{r.trigger !== 'run' ? ` · ${r.trigger.replace('_', ' ')}` : ''}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Collapsible({ title, children, empty, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="collapsible">
      <button className="link" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? '▾' : '▸'} {title}</button>
      {open && <div className="collapsible-body">{children || <p className="muted small">{empty}</p>}</div>}
    </div>
  );
}

function Banner({ tone, title, children, onClose }) {
  return (
    <div className={`banner ${tone}`} role="alert">
      <div className="row space top">
        <b>{title}</b>
        {onClose && <button className="link small" onClick={onClose}>Dismiss</button>}
      </div>
      <div>{children}</div>
    </div>
  );
}

function shortUrl(url, max = 60) {
  try {
    const u = new URL(url);
    const s = u.host + (u.pathname === '/' ? '' : u.pathname);
    return s.length > max ? `${s.slice(0, max - 1)}…` : s;
  } catch {
    return url;
  }
}
