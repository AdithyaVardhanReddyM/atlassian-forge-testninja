// TestNinja results view on a Jira work item (issue panel and issue context).
//
// Three states:
//   Ready    - nothing run yet: the criteria TestNinja found, where and how it will test.
//   Run      - a run in progress or finished: verdict, recording with chapters, one row per
//              criterion with expected and observed, and the evidence the browser collected.
//   History  - earlier runs, newest first.
// While a run is queued or running, the view refreshes every 3 seconds.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { view, router } from '@forge/bridge';
import { cancelRun, getIssueState, getRun, startRun } from './api.js';
import RichText, { shortUrl } from './RichText.jsx';
import * as I from './icons.jsx';

const ACTIVE = ['queued', 'running'];
const STATUS = {
  passed: { label: 'Passed', tone: 'success' },
  failed: { label: 'Failed', tone: 'danger' },
  could_not_verify: { label: 'Could not verify', tone: 'warning' },
  not_tested: { label: 'Not tested', tone: 'neutral' },
  overridden: { label: 'Accepted', tone: 'discovery' },
  pending: { label: 'Waiting', tone: 'neutral' },
};
const SCREENS = [
  { key: 'desktop', label: 'Desktop', size: '1440 × 900' },
  { key: 'tablet', label: 'Tablet', size: '820 × 1180' },
  { key: 'phone', label: 'Phone', size: '390 × 844' },
];

const clock = (s) => {
  if (s == null) return '';
  const t = Math.max(0, Math.round(s));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
};
const when = (iso) => {
  if (!iso) return '';
  const mins = Math.round((Date.now() - new Date(iso)) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  if (mins < 24 * 60) return `${Math.round(mins / 60)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
};
const secondsBetween = (a, b) => (a && b ? Math.max(0, (new Date(b) - new Date(a)) / 1000) : null);
const open = (e, url) => { e.preventDefault(); router.open(url).catch(() => {}); };

export default function App() {
  const [issueKey, setIssueKey] = useState(null);
  const [data, setData] = useState(null);
  const [pinned, setPinned] = useState(null);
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
    if (id === latest?.id) { setPinned(null); return; }
    try { setPinned((await getRun(id)).run); } catch (err) { setError(err.message); }
  };

  if (!data && !error) return <div className="tn"><Loading /></div>;
  if (!data) {
    return (
      <div className="tn">
        <Message tone="danger" title="TestNinja could not load">{error}</Message>
        <button className="button" style={{ alignSelf: 'flex-start' }} onClick={() => { setError(null); load(issueKey); }}>Try again</button>
      </div>
    );
  }

  const shown = pinned || latest;
  const runs = [...(latest ? [latest] : []), ...(data.history || [])];
  return (
    <div className="tn">
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {pinned && (
        <div className="pinned">
          <span>Viewing the run from {when(pinned.createdAt)}</span>
          <button className="link" onClick={() => setPinned(null)}>Back to latest</button>
        </div>
      )}
      {shown
        ? <Run key={shown.id} run={shown} ticket={data.ticket} accounts={data.accounts || []} isLatest={!pinned} busy={busy} onRun={start} onCancel={cancel} />
        : <Ready ticket={data.ticket} accounts={data.accounts || []} busy={busy} onRun={start} />}
      {runs.length > 1 && <History runs={runs} current={shown?.id} onOpen={openRun} />}
    </div>
  );
}

// ------------------------------------------------------------------ ready

function Ready({ ticket, accounts = [], busy, onRun, inline = false, onClose, initialAccount }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(ticket.criteria.join('\n'));
  const [preview, setPreview] = useState(ticket.previewUrl || '');
  const [screen, setScreen] = useState('desktop');
  const [notes, setNotes] = useState('');
  const fallback = (accounts.find((a) => a.isDefault) || accounts[0])?.id || 'none';
  const [account, setAccount] = useState(initialAccount !== undefined ? (initialAccount || 'none') : fallback);

  const criteria = editing
    ? draft.split('\n').map((s) => s.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean)
    : ticket.criteria;
  const previewOk = /^https?:\/\/\S+\.\S+/.test(preview.trim());
  const canRun = criteria.length > 0 && previewOk && !busy;

  const source = {
    section: 'From the Acceptance criteria section of the description.',
    gwt: 'From the Given / When / Then scenarios in the description.',
    all_lists: 'No Acceptance criteria heading was found, so these come from lists in the description. Check them before running.',
    none: 'No acceptance criteria found. Add an Acceptance criteria heading with a list under it, or enter them below.',
  }[ticket.source];
  const warn = ticket.guessed || ticket.source === 'none';

  return (
    <section className={inline ? 'setup inline' : 'setup'}>
      <div className="setup-head">
        <h2>{inline ? 'New run' : criteria.length ? `${criteria.length} ${criteria.length === 1 ? 'criterion' : 'criteria'} to test` : 'Nothing to test yet'}</h2>
        {inline && onClose && <button className="link" onClick={onClose}>Cancel</button>}
      </div>
      {source && !inline && <p className={warn ? 'note warn' : 'note'}>{source}</p>}

      {!editing && criteria.length > 0 && (
        <ol className="plain-list">
          {criteria.map((c, i) => <li key={i}><RichText text={c} /></li>)}
        </ol>
      )}
      {(editing || criteria.length === 0) && (
        <textarea className="input" rows={Math.max(4, draft.split('\n').length + 1)} value={draft}
          placeholder="One criterion per line" onChange={(e) => { setDraft(e.target.value); setEditing(true); }} />
      )}
      {criteria.length > 0 && (
        <button className="link small" onClick={() => setEditing(!editing)}>
          {editing ? 'Use the criteria from the description' : 'Edit for this run'}
        </button>
      )}
      {ticket.outOfScope?.length > 0 && !inline && <p className="note">Out of scope, not tested: {ticket.outOfScope.join('; ')}</p>}

      <div className="fields">
        <label className="field">
          <span className="label">Preview address</span>
          <input className="input" value={preview} placeholder="https://your-branch.vercel.app" onChange={(e) => setPreview(e.target.value)} />
          {!ticket.previewUrl && !inline && <span className="help">Add a line such as “Preview: https://…” to the description to fill this in automatically.</span>}
        </label>
        <div className="field">
          <span className="label">Screen</span>
          <div className="segmented" role="radiogroup" aria-label="Screen size">
            {SCREENS.map((s) => (
              <button key={s.key} role="radio" aria-checked={screen === s.key} className={screen === s.key ? 'on' : ''} title={s.size} onClick={() => setScreen(s.key)}>{s.label}</button>
            ))}
          </div>
        </div>
        {accounts.length > 0 && (
          <label className="field">
            <span className="label">Sign in as</span>
            <select className="input" value={account} onChange={(e) => setAccount(e.target.value)}>
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.label} ({a.username})</option>)}
              <option value="none">Don’t sign in</option>
            </select>
          </label>
        )}
        <label className="field">
          <span className="label">Instructions <span className="optional">(optional)</span></span>
          <input className="input" value={notes} placeholder="For example: test as a signed-out visitor" onChange={(e) => setNotes(e.target.value)} />
        </label>
      </div>

      <div className="setup-foot">
        <button className="button primary" disabled={!canRun}
          onClick={() => onRun({
            mode: 'run', previewUrl: preview.trim(), viewport: screen, steering: notes.trim() || undefined,
            criteria: editing ? criteria : undefined, testAccountId: accounts.length ? account : undefined,
          })}>
          {busy ? 'Starting…' : 'Run test'}
        </button>
        <span className="help">Tests in a real browser and records the screen. Usually takes 1–3 minutes.</span>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ run

export function verdictOf(run) {
  if (run.state === 'queued') return { label: 'Queued', tone: 'information' };
  if (run.state === 'running') return { label: 'Testing', tone: 'information' };
  if (run.state === 'error') return { label: 'Run failed', tone: 'danger' };
  if (run.state === 'cancelled') return { label: 'Stopped', tone: 'neutral' };
  const c = run.counts || {};
  if (c.failed) return { label: 'Failed', tone: 'danger' };
  if (c.could_not_verify) return { label: 'Incomplete', tone: 'warning' };
  const ok = (c.passed || 0) + (c.overridden || 0);
  const total = Object.values(c).reduce((a, b) => a + b, 0);
  if (ok > 0 && ok === total) return { label: 'Passed', tone: 'success' };
  return { label: 'Nothing tested', tone: 'neutral' };
}

function Run({ run, ticket, accounts, isLatest, busy, onRun, onCancel }) {
  const active = ACTIVE.includes(run.state);
  const ev = run.evidence || {};
  const verdict = verdictOf(run);
  const total = run.results.length;
  const done = total - run.counts.pending;
  const problems = run.counts.failed + run.counts.could_not_verify;
  const [setup, setSetup] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [playing, setPlaying] = useState(null);
  const [focus, setFocus] = useState(null);
  const player = useRef(null);
  const rows = useRef({});

  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  const elapsed = active ? secondsBetween(run.startedAt || run.createdAt, new Date(now).toISOString())
    : secondsBetween(run.startedAt || run.createdAt, run.finishedAt);
  const current = active ? run.results.find((r) => r.status === 'pending')?.position : null;

  const jump = (r) => {
    setFocus(r.position);
    if (r.startedAt != null) player.current?.seek(r.startedAt);
    rows.current[r.position]?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  };

  const meta = [
    SCREENS.find((s) => s.key === run.viewport)?.label || run.viewport,
    run.previewUrl && <a key="u" href={run.previewUrl} onClick={(e) => open(e, run.previewUrl)}>{shortUrl(run.previewUrl, 32)}</a>,
    run.testAccount && `Signed in as ${run.testAccount}`,
    when(run.createdAt),
    elapsed != null && clock(elapsed),
    run.costUsd > 0 && `$${run.costUsd.toFixed(2)}`,
    run.commit && <span key="c" className="mono">{run.commit.slice(0, 7)}</span>,
  ].filter(Boolean);

  return (
    <section className="run">
      <header className="run-head">
        <div className="verdict">
          <StatusMark tone={verdict.tone} spinning={active} size={20} />
          <div className="verdict-text">
            <span className={`verdict-label tone-${verdict.tone}`}>{verdict.label}</span>
            {active && <span className="verdict-count">{done} of {total} checked</span>}
          </div>
        </div>
        {isLatest && (
          <div className="run-actions">
            {active ? (
              <button className="button" disabled={busy} onClick={onCancel}>Stop</button>
            ) : (
              <>
                {problems > 0 && <button className="button" disabled={busy} onClick={() => onRun({ mode: 'rerun_failed', viewport: run.viewport })}>Re-run failed</button>}
                <button className="button primary" disabled={busy} onClick={() => onRun({ mode: 'rerun', viewport: run.viewport })}>Re-run</button>
                <button className={`button subtle square ${setup ? 'on' : ''}`} title="Change criteria, preview, screen or account" aria-label="Change setup" aria-expanded={setup} onClick={() => setSetup(!setup)}><I.More /></button>
              </>
            )}
          </div>
        )}
      </header>

      {(active || !ev.recordingUrl) && <Progress results={run.results} current={current} playing={playing} onPick={jump} />}
      {!active && <div className="summary"><RichText text={run.summary} /></div>}
      <div className="meta">{meta.map((m, i) => <React.Fragment key={i}>{i > 0 && <span className="sep" aria-hidden="true">·</span>}<span>{m}</span></React.Fragment>)}</div>

      {setup && isLatest && !active && (
        <Ready inline ticket={{ ...ticket, previewUrl: run.previewUrl }} accounts={accounts} initialAccount={run.testAccountId}
          busy={busy} onClose={() => setSetup(false)} onRun={(p) => { setSetup(false); onRun(p); }} />
      )}
      {run.error && <Message tone="danger" title="The run stopped">{run.error}</Message>}
      {ev.agentNotes && <Message tone="warning" title="Note">{ev.agentNotes}</Message>}

      {ev.recordingUrl && <Recording ref={player} ev={ev} results={run.results} onPlaying={setPlaying} onPick={jump} />}

      <ol className="criteria">
        {run.results.map((r) => (
          <Criterion key={r.position} r={r} live={active} current={r.position === current}
            highlighted={r.position === playing || r.position === focus}
            refFn={(el) => { rows.current[r.position] = el; }}
            onJump={ev.recordingUrl && r.startedAt != null ? () => jump(r) : null} />
        ))}
      </ol>

      {!active && <Evidence ev={ev} />}
    </section>
  );
}

export function StatusMark({ tone, spinning = false, size = 16 }) {
  if (spinning) return <span className="spinner" style={{ width: size, height: size }} aria-hidden="true" />;
  const Icon = {
    success: I.CheckCircle, danger: I.CrossCircle, warning: I.WarnCircle,
    discovery: I.CheckCircle, information: I.InfoCircle,
  }[tone] || I.EmptyCircle;
  return <Icon className={`mark tone-${tone}`} width={size} height={size} />;
}

function Progress({ results, current, playing, onPick }) {
  return (
    <div className="progress" aria-label="Criteria">
      {results.map((r) => {
        const tone = r.status === 'pending' ? (r.position === current ? 'active' : 'empty') : STATUS[r.status]?.tone;
        return (
          <button key={r.position} className={`seg tone-${tone} ${r.position === playing ? 'playing' : ''}`}
            title={`${r.position}. ${STATUS[r.status]?.label}`} aria-label={`Criterion ${r.position}: ${STATUS[r.status]?.label}`} onClick={() => onPick(r)} />
        );
      })}
    </div>
  );
}

const Recording = React.forwardRef(function Recording({ ev, results, onPlaying, onPick }, ref) {
  const video = useRef(null);
  const [t, setT] = useState(0);
  const duration = ev.recordingSeconds || 0;
  const chapters = useMemo(() => results.filter((r) => r.startedAt != null && r.judgedAt != null), [results]);
  const firstProblem = chapters.find((r) => r.status === 'failed' || r.status === 'could_not_verify');

  React.useImperativeHandle(ref, () => ({
    seek: (s) => {
      if (!video.current) return;
      video.current.currentTime = s;
      video.current.play().catch(() => {});
    },
  }));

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

  const tick = () => {
    const v = video.current;
    setT(v.currentTime);
    const c = chapters.find((r) => v.currentTime >= r.startedAt && v.currentTime <= r.judgedAt + 0.5);
    onPlaying(c && !v.paused ? c.position : null);
  };

  return (
    <figure className="recording">
      <div className="video">
        <video ref={video} src={ev.recordingUrl} controls preload="metadata" playsInline
          onTimeUpdate={tick} onPlay={tick} onPause={() => onPlaying(null)}
          onLoadedMetadata={() => { if (firstProblem && video.current) video.current.currentTime = firstProblem.startedAt; }} />
      </div>
      {duration > 0 && chapters.length > 0 && (
        <div className="chapters" aria-label="Chapters">
          {chapters.map((c) => (
            <button key={c.position} className={`chapter tone-${STATUS[c.status]?.tone}`}
              style={{ left: `${(100 * c.startedAt) / duration}%`, width: `calc(${Math.max(1, (100 * (c.judgedAt - c.startedAt)) / duration)}% - 2px)` }}
              title={`${c.position}. ${STATUS[c.status]?.label} · ${clock(c.startedAt)}`} aria-label={`Play criterion ${c.position}`} onClick={() => onPick(c)} />
          ))}
          <span className="playhead" style={{ left: `${Math.min(100, (100 * t) / duration)}%` }} />
        </div>
      )}
      <figcaption className="help">
        {firstProblem ? `Starts at criterion ${firstProblem.position}, the first problem. ` : ''}
        Press <kbd>N</kbd> or <kbd>P</kbd> to move between criteria.
      </figcaption>
    </figure>
  );
});

function Criterion({ r, live, current, highlighted, onJump, refFn }) {
  const s = STATUS[r.status] || STATUS.pending;
  const problem = r.status === 'failed' || r.status === 'could_not_verify';
  const pending = r.status === 'pending';
  const [expanded, setExpanded] = useState(problem);
  useEffect(() => { if (problem) setExpanded(true); }, [problem]);
  const label = pending ? (live && current ? 'Testing' : live ? 'Waiting' : s.label) : s.label;

  return (
    <li ref={refFn} className={`criterion ${highlighted ? 'highlighted' : ''} ${pending ? 'pending' : ''}`}>
      <button className="criterion-row" onClick={() => !pending && setExpanded(!expanded)} aria-expanded={expanded} disabled={pending}>
        <StatusMark tone={pending ? 'empty' : s.tone} spinning={pending && live && current} />
        <span className="criterion-text"><RichText text={r.criterion} /></span>
        <span className={`criterion-status tone-${pending ? 'neutral' : s.tone}`}>{label}</span>
        {!pending && <I.Chevron className={`chevron ${expanded ? 'open' : ''}`} />}
      </button>
      {expanded && !pending && (
        <div className="criterion-detail">
          {r.expected && <Finding label="Expected" text={r.expected} />}
          <Finding label={r.status === 'could_not_verify' ? 'What blocked it' : 'Observed'} tone={problem ? s.tone : null}
            text={r.status === 'could_not_verify' ? (r.observed || r.blocker) : r.observed} />
          {r.overrideReason && <Finding label="Accepted because" text={r.overrideReason} />}
          {r.screenshotUrl && (
            <a className="screenshot" href={r.screenshotUrl} onClick={(e) => open(e, r.screenshotUrl)} title="Open full size">
              <img src={r.screenshotUrl} alt={`The page when criterion ${r.position} was judged`} loading="lazy" />
            </a>
          )}
          {(onJump || r.attempts > 1) && (
            <div className="criterion-foot">
              {onJump && <button className="link small" onClick={onJump}><I.Play /> Watch from {clock(r.startedAt)}</button>}
              {r.attempts > 1 && <span className="help">Checked {r.attempts} times before reporting</span>}
            </div>
          )}
        </div>
      )}
    </li>
  );
}

function Finding({ label, text, tone }) {
  if (!text) return null;
  return (
    <div className={`finding ${tone ? `tone-${tone}` : ''}`}>
      <div className="finding-label">{label}</div>
      <RichText text={text} />
    </div>
  );
}

function Evidence({ ev }) {
  const errors = ev.consoleErrors || [];
  const requests = ev.failedRequests || [];
  const notTested = ev.notTested || [];
  const tabs = [
    { key: 'console', label: 'Console errors', count: errors.length },
    { key: 'network', label: 'Failed requests', count: requests.length },
    ...(notTested.length ? [{ key: 'skipped', label: 'Not tested', count: notTested.length, neutral: true }] : []),
    ...(ev.contactSheetUrl ? [{ key: 'frames', label: 'Screen changes' }] : []),
  ];
  const [tab, setTab] = useState(null);
  if (!ev.recordingUrl && !errors.length && !requests.length && !notTested.length) return null;
  return (
    <div className="evidence">
      <div className="tabs" role="tablist">
        {tabs.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} className={tab === t.key ? 'on' : ''} onClick={() => setTab(tab === t.key ? null : t.key)}>
            {t.label}
            {t.count !== undefined && <span className={`count ${t.count && !t.neutral ? 'bad' : ''}`}>{t.count}</span>}
          </button>
        ))}
      </div>
      {tab === 'console' && (errors.length
        ? <ul className="log mono">{errors.map((e, i) => <li key={i}><span className="log-kind">{e.kind === 'uncaught' ? 'Uncaught' : 'Error'}</span><span>{e.text}</span></li>)}</ul>
        : <p className="empty">No errors in the browser console during the run.</p>)}
      {tab === 'network' && (requests.length
        ? <ul className="log mono">{requests.map((q, i) => <li key={i}><span className="log-kind">{q.status}</span><span>{q.method} {shortUrl(q.url, 80)}</span></li>)}</ul>
        : <p className="empty">Every request the page made succeeded.</p>)}
      {tab === 'skipped' && <ul className="log">{notTested.map((n, i) => <li key={i}><RichText text={`**${n.what}**: ${n.why}`} /></li>)}</ul>}
      {tab === 'frames' && (
        <a href={ev.contactSheetUrl} onClick={(e) => open(e, ev.contactSheetUrl)}>
          <img className="frames" src={ev.contactSheetUrl} alt="Every visual change during the run" loading="lazy" />
        </a>
      )}
    </div>
  );
}

function History({ runs, current, onOpen }) {
  return (
    <section className="history">
      <h3>History</h3>
      <ul>
        {runs.map((r) => {
          const v = verdictOf(r);
          return (
            <li key={r.id}>
              <button className={`history-row ${r.id === current ? 'on' : ''}`} onClick={() => onOpen(r.id)}>
                <StatusMark tone={v.tone} size={14} />
                <span className="history-line">{r.statusLine}</span>
                <span className="history-when">{when(r.createdAt)}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function Message({ tone, title, children, onClose }) {
  return (
    <div className={`message tone-${tone}`} role="alert">
      <StatusMark tone={tone} />
      <div className="message-body">
        <strong>{title}</strong>
        <RichText text={typeof children === 'string' ? children : String(children ?? '')} />
      </div>
      {onClose && <button className="link small" onClick={onClose}>Dismiss</button>}
    </div>
  );
}

export function Loading() {
  return <div className="loading"><span className="spinner" aria-hidden="true" /> Loading TestNinja</div>;
}
