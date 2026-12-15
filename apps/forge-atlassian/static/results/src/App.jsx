// TestNinja results view on a Jira work item (issue panel and issue context).
//
// Ready    - nothing run yet: the criteria TestNinja found and the run settings.
// Run      - the result card (score ring, verdict, summary), the recording with a chapter strip
//            and a "now playing" line, one card per criterion with expected and observed side by
//            side, and evidence tiles for console errors, failed requests and what was not tested.
// History  - earlier runs.
// While a run is queued or running the view refreshes every 3 seconds.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { view, router } from '@forge/bridge';
import { cancelRun, getIssueState, getRun, reviewPullRequest, startRun } from './api.js';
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
  { key: 'desktop', label: 'Desktop', size: '1440 × 900', Icon: I.Desktop },
  { key: 'tablet', label: 'Tablet', size: '820 × 1180', Icon: I.Tablet },
  { key: 'phone', label: 'Phone', size: '390 × 844', Icon: I.Phone },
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
  const pullRequests = (data.pullRequests || []).map((pr) => (
    <PullRequestCard key={pr.id} pr={pr} me={data.accountId}
      onReviewed={(prs) => setData((d) => ({ ...d, pullRequests: prs }))} />
  ));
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
        ? <Run key={shown.id} run={shown} runNumber={runs.length - runs.findIndex((r) => r.id === shown.id)} runCount={runs.length} ticket={data.ticket} accounts={data.accounts || []} isLatest={!pinned} busy={busy} onRun={start} onCancel={cancel} pullRequests={pullRequests} />
        : <>{pullRequests}<Ready ticket={data.ticket} accounts={data.accounts || []} busy={busy} onRun={start} /></>}
      {runs.length > 1 && <History runs={runs} current={shown?.id} onOpen={openRun} />}
    </div>
  );
}

// ------------------------------------------------------------------ ready

function Ready({ ticket, accounts = [], busy, onRun, inline = false, onClose, initialAccount }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(ticket.criteria.join('\n'));
  const [preview, setPreview] = useState(ticket.previewUrl || '');
  const [editPreview, setEditPreview] = useState(!ticket.previewUrl);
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
    section: 'From the Acceptance criteria section',
    gwt: 'From the Given / When / Then scenarios',
    all_lists: 'No Acceptance criteria heading, so these come from lists in the description. Check them first.',
    none: 'No acceptance criteria found. Add an Acceptance criteria heading with a list, or write them here.',
  }[ticket.source];
  const warn = ticket.guessed || ticket.source === 'none';

  return (
    <section className={inline ? 'card setup inline' : 'card setup hero'}>
      {!inline && <Brand>Ready when you are</Brand>}
      <div className="card-head">
        <div>
          {inline && <div className="eyebrow">New run</div>}
          <h2>{criteria.length ? `${criteria.length} acceptance ${criteria.length === 1 ? 'criterion' : 'criteria'}` : 'No criteria yet'}</h2>
        </div>
        {inline && onClose
          ? <button className="button subtle" onClick={onClose}>Cancel</button>
          : <span className="pill neutral">Not tested</span>}
      </div>
      {source && !inline && <p className={warn ? 'source warn' : 'source'}>{warn ? <I.WarnCircle className="mark tone-warning" width={14} height={14} /> : <I.CheckCircle className="mark tone-success" width={14} height={14} />}{source}</p>}

      {!editing && criteria.length > 0 && (
        <ol className="numbered">
          {criteria.map((c, i) => <li key={i}><span className="badge-num">{i + 1}</span><RichText text={c} /></li>)}
        </ol>
      )}
      {(editing || criteria.length === 0) && (
        <textarea className="input" rows={Math.max(4, draft.split('\n').length + 1)} value={draft}
          placeholder="One criterion per line" onChange={(e) => { setDraft(e.target.value); setEditing(true); }} />
      )}
      {criteria.length > 0 && (
        <button className="link small" onClick={() => setEditing(!editing)}>
          <I.Pencil /> {editing ? 'Use the criteria from the description' : 'Edit for this run'}
        </button>
      )}
      {ticket.outOfScope?.length > 0 && !inline && (
        <p className="source"><I.EyeOff width={14} height={14} />Out of scope: {ticket.outOfScope.join('; ')}</p>
      )}

      <div className="settings-grid">
        <div className="setting">
          <span className="setting-label"><I.Globe /> Preview</span>
          {editPreview ? (
            <input className="input" value={preview} placeholder="https://your-branch.vercel.app" onChange={(e) => setPreview(e.target.value)} autoFocus={!ticket.previewUrl && !inline} />
          ) : (
            <div className="setting-value">
              <a href={preview} onClick={(e) => open(e, preview)} className="mono-url">{shortUrl(preview, 44)}</a>
              <button className="button subtle square small" aria-label="Change preview address" title="Change" onClick={() => setEditPreview(true)}><I.Pencil /></button>
            </div>
          )}
        </div>
        <div className="setting">
          <span className="setting-label"><I.Desktop /> Screen</span>
          <div className="segmented" role="radiogroup" aria-label="Screen size">
            {SCREENS.map((s) => (
              <button key={s.key} role="radio" aria-checked={screen === s.key} className={screen === s.key ? 'on' : ''} title={s.size} onClick={() => setScreen(s.key)}>
                <s.Icon /> {s.label}
              </button>
            ))}
          </div>
        </div>
        {accounts.length > 0 && (
          <div className="setting">
            <span className="setting-label"><I.Person /> Sign in</span>
            <select className="input" value={account} onChange={(e) => setAccount(e.target.value)} aria-label="Sign in as">
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.label} ({a.username})</option>)}
              <option value="none">Don’t sign in</option>
            </select>
          </div>
        )}
        <div className="setting">
          <span className="setting-label"><I.Note /> Notes</span>
          <input className="input" value={notes} placeholder="Optional, e.g. test as a signed-out visitor" onChange={(e) => setNotes(e.target.value)} aria-label="Instructions for the agent" />
        </div>
      </div>

      <div className="setup-foot">
        <button className="button primary large" disabled={!canRun}
          onClick={() => onRun({
            mode: 'run', previewUrl: preview.trim(), viewport: screen, steering: notes.trim() || undefined,
            criteria: editing ? criteria : undefined, testAccountId: accounts.length ? account : undefined,
          })}>
          {busy ? <><span className="spinner small light" /> Starting</> : <><I.Play /> Run test</>}
        </button>
        <span className="help">Real browser, screen recorded. Usually 1–3 minutes.</span>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ run

// TestNinja's voice: short, confident verdicts a reviewer can read at a glance.
export function verdictOf(run) {
  if (run.state === 'queued') return { label: 'Getting ready', tone: 'information' };
  if (run.state === 'running') return { label: 'On it', tone: 'information' };
  if (run.state === 'error') return { label: 'Run failed', tone: 'danger' };
  if (run.state === 'cancelled') return { label: 'Stopped', tone: 'neutral' };
  const c = run.counts || {};
  if (c.failed) return { label: 'Needs work', tone: 'danger' };
  if (c.could_not_verify) return { label: 'Blocked', tone: 'warning' };
  const ok = (c.passed || 0) + (c.overridden || 0);
  const total = Object.values(c).reduce((a, b) => a + b, 0);
  if (ok > 0 && ok === total) return { label: 'All clear', tone: 'success' };
  return { label: 'Nothing tested', tone: 'neutral' };
}

function Brand({ children }) {
  return (
    <div className="brand">
      <img src="./ninja.png" alt="" width="20" height="20" />
      <span className="brand-name">TestNinja</span>
      {children && <span className="brand-sub">{children}</span>}
    </div>
  );
}

function Run({ run, runNumber, runCount, ticket, accounts, isLatest, busy, onRun, onCancel, pullRequests }) {
  const active = ACTIVE.includes(run.state);
  const ev = run.evidence || {};
  const verdict = verdictOf(run);
  const total = run.results.length;
  const done = total - run.counts.pending;
  const passed = run.counts.passed + run.counts.overridden;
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
  const screen = SCREENS.find((s) => s.key === run.viewport) || SCREENS[0];

  const jump = (r) => {
    setFocus(r.position);
    if (r.startedAt != null) player.current?.seek(r.startedAt);
    rows.current[r.position]?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  };

  return (
    <section className="run">
      <div className={`card hero state-${verdict.tone}`}>
        <Brand>{run.pullRequest ? `Pull request #${run.pullRequest}, run ${runNumber} of ${runCount}` : runCount > 1 ? `Run ${runNumber} of ${runCount}` : 'First run'}</Brand>
        <div className="hero-main">
          <ScoreRing results={run.results} current={current} value={active ? done : passed} total={total} onPick={jump} />
          <div className="hero-text">
            <div className="hero-title">
              {active && <span className="spinner small" aria-hidden="true" />}
              <span className={`tone-${verdict.tone}`}>{verdict.label}</span>
            </div>
            <div className="hero-summary">
              {active
                ? (current ? <>Checking criterion {current}: <RichText text={run.results.find((r) => r.position === current)?.criterion || ''} /></> : 'Starting the browser…')
                : <RichText text={run.summary} />}
            </div>
            <div className="chips">
              <span className="chip"><screen.Icon /> {screen.label}</span>
              {run.testAccount && <span className="chip"><I.Person /> {run.testAccount}</span>}
              {elapsed != null && <span className="chip"><I.Clock /> {clock(elapsed)}</span>}
              {run.costUsd > 0 && <span className="chip">${run.costUsd.toFixed(2)}</span>}
            </div>
          </div>
        </div>
        <div className="hero-foot">
          <div className="hero-meta">
            {run.previewUrl && <a href={run.previewUrl} onClick={(e) => open(e, run.previewUrl)}><I.Globe /> {shortUrl(run.previewUrl, 34)}</a>}
            <span>{when(run.createdAt)}</span>
            {run.commit && <span className="mono">{run.commit.slice(0, 7)}</span>}
          </div>
          {isLatest && (
            <div className="hero-actions">
              {active ? (
                <button className="button" disabled={busy} onClick={onCancel}><I.Stop /> Stop</button>
              ) : (
                <>
                  <button className={`button subtle square ${setup ? 'on' : ''}`} title="Change criteria, preview, screen or account" aria-label="Change setup" aria-expanded={setup} onClick={() => setSetup(!setup)}><I.Sliders /></button>
                  {problems > 0 && <button className="button" disabled={busy} onClick={() => onRun({ mode: 'rerun_failed', viewport: run.viewport })}>Re-run {problems === 1 ? 'failed' : `${problems} failed`}</button>}
                  <button className="button primary" disabled={busy} onClick={() => onRun({ mode: 'rerun', viewport: run.viewport })}><I.Refresh /> Re-run</button>
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {run.outdated && <Message tone="information" title="Outdated">A newer commit was pushed after this run. Its results no longer count for approval.</Message>}
      {run.steering && run.trigger !== 'baseline' && (
        <Message tone="information" title={run.trigger === 'comment' ? 'Asked for in a pull request comment' : 'Instructions for the tester'}>
          {run.steering}
        </Message>
      )}
      <MainCheck check={run.mainCheck} results={run.results} />
      {pullRequests}

      {setup && isLatest && !active && (
        <Ready inline ticket={{ ...ticket, previewUrl: run.previewUrl }} accounts={accounts} initialAccount={run.testAccountId}
          busy={busy} onClose={() => setSetup(false)} onRun={(p) => { setSetup(false); onRun(p); }} />
      )}
      {run.error && <Message tone="danger" title="The run stopped">{run.error}</Message>}
      {ev.agentNotes && <Message tone="warning" title="Note">{ev.agentNotes}</Message>}

      {ev.recordingUrl && <Recording ref={player} ev={ev} results={run.results} playing={playing} onPlaying={setPlaying} onPick={jump} />}

      <div className="section-title">
        <h3>Acceptance criteria</h3>
        <span className="help">{active ? `${done} of ${total} checked` : `${passed} of ${total} passed`}</span>
      </div>
      <ol className="criteria">
        {run.results.map((r) => (
          <Criterion key={r.position} r={r} live={active} current={r.position === current} branch={run.mainCheck?.branch}
            highlighted={r.position === playing || r.position === focus}
            refFn={(el) => { rows.current[r.position] = el; }}
            onJump={ev.recordingUrl && r.startedAt != null ? () => jump(r) : null} />
        ))}
      </ol>

      {!active && <Evidence ev={ev} />}
    </section>
  );
}

// The pull request this work item is being built in: its merge status, and the review that
// unlocks the merge check. Approvals belong to one commit; a new commit needs a new review.
const PR_TONE = (pr) => (pr.state === 'merged' ? (pr.mergeAllowed ? 'success' : 'warning')
  : pr.state === 'declined' ? 'neutral'
  : pr.mergeAllowed ? 'success'
  : /Changes requested|did not finish|build failed/.test(pr.status) ? 'danger'
    : /Awaiting approval/.test(pr.status) ? 'warning'
      : /Testing|Queued/.test(pr.status) ? 'information' : 'neutral');

function PullRequestCard({ pr, me, onReviewed }) {
  const [mode, setMode] = useState(null); // 'approved' | 'changes_requested'
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const isAuthor = pr.authorAccountId && me && pr.authorAccountId === me;
  const blockedAsAuthor = isAuthor && !pr.authorMayApprove;
  const canReview = pr.state === 'open' && /Awaiting approval|Approved|Changes requested/.test(pr.status);
  const tone = PR_TONE(pr);
  const short = pr.commit?.slice(0, 7);
  const gate = pr.state === 'merged'
    ? (pr.mergeAllowed
      ? { title: 'Merged', text: `Commit ${short} was approved here before it merged.` }
      : { title: 'Merged without approval', text: `Commit ${short} merged before anyone approved it here.` })
    : pr.state === 'declined'
      ? { title: 'Declined', text: 'This pull request was closed without merging.' }
      : pr.mergeAllowed
        ? { title: 'Merge allowed', text: 'The TestNinja merge check passes for this commit.' }
        : { title: 'Merge blocked', text: 'The TestNinja merge check passes once the current commit is approved here.' };

  const submit = async () => {
    setBusy(true);
    try {
      const res = await reviewPullRequest(pr.id, mode, reason.trim() || undefined);
      onReviewed(res.pullRequests);
      setMode(null);
      setReason('');
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card pr">
      <div className="pr-head">
        <span className="pr-icon"><I.PullRequest /></span>
        <div className="pr-title">
          <a href={pr.url || '#'} onClick={(e) => pr.url && open(e, pr.url)}>
            <span className="pr-number">#{pr.number}</span> {pr.title}
          </a>
          <div className="pr-meta">
            <span><I.Branch /> {pr.branch}</span>
            {pr.commit && <span className="mono"><I.Commit /> {pr.commit.slice(0, 7)}</span>}
            <span>{pr.repo}</span>
          </div>
        </div>
        <span className={`pill ${tone}`}>{pr.state === 'merged' ? 'Merged' : pr.state === 'declined' ? 'Declined' : pr.status}</span>
      </div>

      <div className="pr-gate">
        <I.Shield className={`gate-icon tone-${tone}`} />
        <div className="gate-text">
          <strong>{gate.title}</strong>
          <span>{gate.text}</span>
        </div>
      </div>

      {pr.state === 'open' && !pr.previewUrl && pr.previewNote && (
        <div className="pr-note"><I.InfoCircle /><RichText text={pr.previewNote} /></div>
      )}

      {pr.approval && (
        <div className={`review-note ${pr.approval.decision === 'approved' ? 'ok' : 'bad'}`}>
          <StatusMark tone={pr.approval.decision === 'approved' ? 'success' : 'danger'} size={14} />
          <span>
            {pr.approval.decision === 'approved' ? 'Approved' : 'Changes requested'}
            {pr.approval.accountId === me ? ' by you' : pr.approval.accountId === pr.authorAccountId ? ' by its author' : ''} {when(pr.approval.at)}
            {pr.approval.reason && <>: <RichText text={pr.approval.reason} /></>}
          </span>
        </div>
      )}

      {canReview && !mode && (
        <div className="pr-actions">
          {blockedAsAuthor ? (
            <span className="help">You opened this pull request, so someone else needs to review it.</span>
          ) : (
            <>
              {pr.approval?.decision !== 'approved' && (
                <button className="button primary" onClick={() => setMode('approved')}><I.Check /> Approve</button>
              )}
              {pr.approval?.decision !== 'changes_requested' && (
                <button className="button" onClick={() => setMode('changes_requested')}>Request changes</button>
              )}
            </>
          )}
        </div>
      )}
      {mode && (
        <div className="review-form">
          <label className="field">
            <span className="label">{mode === 'approved' ? 'Note for the record' : 'What needs to change'}</span>
            <textarea className="input" rows={2} value={reason} autoFocus onChange={(e) => setReason(e.target.value)}
              placeholder={mode === 'approved' ? 'Required if a failure is new in this pull request' : 'For example: search must ignore case'} />
          </label>
          {error && <p className="form-error">{error}</p>}
          <div className="pr-actions">
            <button className={`button ${mode === 'approved' ? 'primary' : ''}`} disabled={busy} onClick={submit}>
              {busy ? 'Saving…' : mode === 'approved' ? `Approve commit ${pr.commit?.slice(0, 7)}` : 'Request changes'}
            </button>
            <button className="button subtle" onClick={() => { setMode(null); setError(null); }}>Cancel</button>
          </div>
        </div>
      )}
    </section>
  );
}

// A ring with one arc per criterion, coloured by result: the whole run at a glance.
function ScoreRing({ results, current, value, total, onPick }) {
  const size = 96;
  const stroke = 8;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const n = Math.max(results.length, 1);
  // Round caps reach half a stroke past each end, so the visible gap is the gap plus one stroke.
  const gap = n > 1 ? stroke + 5 : 0;
  const seg = Math.max(0.5, c / n - gap);
  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <g transform={`rotate(-90 ${size / 2} ${size / 2})`}>
          {results.map((res, i) => {
            const tone = res.status === 'pending' ? (res.position === current ? 'active' : 'empty') : STATUS[res.status]?.tone;
            return (
              <circle key={res.position} className={`arc tone-${tone}`} cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke}
                strokeDasharray={`${seg} ${c - seg}`} strokeDashoffset={-(i * (c / n)) - gap / 2} strokeLinecap="round"
                onClick={() => onPick(res)} style={{ cursor: 'pointer', pointerEvents: 'stroke' }}>
                <title>{`${res.position}. ${STATUS[res.status]?.label}`}</title>
              </circle>
            );
          })}
        </g>
      </svg>
      <div className="ring-label"><strong>{value}</strong><span>/{total}</span></div>
    </div>
  );
}

const Recording = React.forwardRef(function Recording({ ev, results, playing, onPlaying, onPick }, ref) {
  const video = useRef(null);
  const [t, setT] = useState(0);
  const duration = ev.recordingSeconds || 0;
  const chapters = useMemo(() => results.filter((r) => r.startedAt != null && r.judgedAt != null)
    .sort((a, b) => a.startedAt - b.startedAt), [results]);
  const firstProblem = chapters.find((r) => r.status === 'failed' || r.status === 'could_not_verify');
  const onScreen = chapters.find((c) => t >= c.startedAt && t <= c.judgedAt + 0.5);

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
    <figure className="card recording">
      <div className="video">
        <video ref={video} src={ev.recordingUrl} controls preload="metadata" playsInline
          onTimeUpdate={tick} onPlay={tick} onPause={() => onPlaying(null)}
          onLoadedMetadata={() => { if (firstProblem && video.current) { video.current.currentTime = firstProblem.startedAt; setT(firstProblem.startedAt); } }} />
      </div>
      {duration > 0 && chapters.length > 0 && (
        <div className="player-bar">
          <div className="track" aria-hidden="true">
            {chapters.map((c) => (
              <span key={c.position} className={`track-seg tone-${STATUS[c.status]?.tone}`}
                style={{ left: `${(100 * c.startedAt) / duration}%`, width: `${Math.max(0.8, (100 * (c.judgedAt - c.startedAt)) / duration)}%` }} />
            ))}
            <span className="track-head" style={{ left: `${Math.min(100, (100 * t) / duration)}%` }} />
          </div>
          <div className="chapters" aria-label="Chapters">
            {chapters.map((c) => (
              <button key={c.position} className={`chapter ${onScreen?.position === c.position ? 'on' : ''}`}
                title={`Criterion ${c.position}: ${c.criterion}`} onClick={() => onPick(c)}>
                <StatusMark tone={STATUS[c.status]?.tone} size={14} />
                <span className="chapter-name">Criterion {c.position}</span>
                <span className="chapter-time">{clock(c.startedAt)}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </figure>
  );
});

// Whether a pull request's failures also happen on the branch it merges into.
function MainCheck({ check, results }) {
  if (!check) return null;
  const failed = results.filter((r) => r.status === 'failed');
  const branch = check.branch || 'the target branch';
  const one = failed.length === 1;
  if (check.state === 'skipped') return <Message tone="information" title={`Not checked on ${branch}`}>{check.note || ''}</Message>;
  if (!failed.length) return null;
  if (check.state === 'queued' || check.state === 'running') {
    return (
      <Message tone="information" title={`Checking ${one ? 'the failure' : 'the failures'} on ${branch}`}>
        {`TestNinja is trying ${one ? 'the failed criterion' : `the ${failed.length} failed criteria`} on ${branch} to see whether this pull request caused ${one ? 'it' : 'them'}.`}
      </Message>
    );
  }
  const old = failed.filter((r) => r.mainStatus === 'failed').length;
  const caused = failed.filter((r) => r.mainStatus === 'passed').length;
  const fresh = failed.length - old;
  if (!old && caused === failed.length) {
    return (
      <Message tone="warning" title="New in this pull request">
        {`${one ? 'The failure does' : `The ${failed.length} failures do`} not happen on ${branch}, so this pull request caused ${one ? 'it' : 'them'}.`}
      </Message>
    );
  }
  if (!old) {
    return (
      <Message tone="information" title={`Could not confirm on ${branch}`}>
        {`TestNinja could not tell whether ${one ? 'this failure happens' : 'these failures happen'} on ${branch} as well, so ${one ? 'it counts' : 'they count'} as new.`}
      </Message>
    );
  }
  const title = `${old === failed.length ? (old === 1 ? 'The failure' : 'All failures') : `${old} of ${failed.length} failures`} also ${old === 1 ? 'happens' : 'happen'} on ${branch}`;
  const them = old === 1 ? 'it' : 'them';
  const rest = fresh > 0 ? ` ${fresh === 1 ? 'One failure is' : `${fresh} failures are`} new and still ${fresh === 1 ? 'needs' : 'need'} a reason to approve.` : '';
  return <Message tone="information" title={title}>{`This pull request did not cause ${them}, so approving needs no reason for ${them}.${rest}`}</Message>;
}

function Criterion({ r, live, current, highlighted, onJump, refFn, branch }) {
  const s = STATUS[r.status] || STATUS.pending;
  const problem = r.status === 'failed' || r.status === 'could_not_verify';
  const pending = r.status === 'pending';
  const [expanded, setExpanded] = useState(problem);
  useEffect(() => { if (problem) setExpanded(true); }, [problem]);
  const label = pending ? (live && current ? 'Testing now' : live ? 'Up next' : s.label) : s.label;
  const tone = pending ? (live && current ? 'information' : 'neutral') : s.tone;

  return (
    <li ref={refFn} className={`criterion state-${tone} ${highlighted ? 'highlighted' : ''} ${pending ? 'pending' : ''} ${expanded ? 'expanded' : ''}`}>
      <button className="criterion-row" onClick={() => !pending && setExpanded(!expanded)} aria-expanded={expanded} disabled={pending}>
        <span className={`badge-num tone-${tone}`}>{live && current && pending ? <span className="spinner tiny light" /> : r.position}</span>
        <span className="criterion-text"><RichText text={r.criterion} /></span>
        <span className="criterion-pills">
          <span className={`pill ${tone}`}>{label}</span>
          {r.status === 'failed' && r.mainStatus === 'failed' && <span className="pill neutral" title={`This criterion fails on ${branch || 'the target branch'} too`}>Also on {branch || 'target'}</span>}
          {r.status === 'failed' && r.mainStatus === 'passed' && <span className="pill warning" title={`This criterion passes on ${branch || 'the target branch'}`}>New</span>}
        </span>
      </button>
      {expanded && !pending && (
        <div className="criterion-detail">
          <div className="compare">
            {r.expected && <Finding label="Expected" text={r.expected} />}
            <Finding label={r.status === 'could_not_verify' ? 'What blocked it' : 'Observed'} tone={s.tone}
              text={r.status === 'could_not_verify' ? (r.observed || r.blocker) : r.observed} />
          </div>
          {r.overrideReason && <Finding label="Accepted because" text={r.overrideReason} />}
          <div className="criterion-foot">
            {r.screenshotUrl && (
              <a className="screenshot" href={r.screenshotUrl} onClick={(e) => open(e, r.screenshotUrl)} title="Open full size">
                <img src={r.screenshotUrl} alt={`The page when criterion ${r.position} was judged`} loading="lazy" />
              </a>
            )}
            <div className="criterion-actions">
              {onJump && <button className="button small" onClick={onJump}><I.Play /> Watch from {clock(r.startedAt)}</button>}
              {r.attempts > 1 && <span className="help">Checked {r.attempts} times before reporting</span>}
            </div>
          </div>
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
  const tiles = [
    { key: 'console', label: 'Console errors', count: errors.length, Icon: I.Terminal, bad: errors.length > 0 },
    { key: 'network', label: 'Failed requests', count: requests.length, Icon: I.Network, bad: requests.length > 0 },
    { key: 'skipped', label: 'Not tested', count: notTested.length, Icon: I.EyeOff, bad: false },
  ];
  const [tab, setTab] = useState(null);
  if (!ev.recordingUrl && !errors.length && !requests.length && !notTested.length) return null;
  return (
    <div className="evidence">
      <div className="section-title"><h3>Evidence</h3>{ev.contactSheetUrl && <a className="link small" href={ev.contactSheetUrl} onClick={(e) => open(e, ev.contactSheetUrl)}><I.External /> Every screen change</a>}</div>
      <div className="tiles">
        {tiles.map((t) => (
          <button key={t.key} className={`tile ${tab === t.key ? 'on' : ''} ${t.bad ? 'bad' : t.count === 0 ? 'clean' : ''}`} aria-expanded={tab === t.key}
            onClick={() => setTab(tab === t.key ? null : t.key)}>
            <span className="tile-top"><t.Icon /><span className="tile-count">{t.count}</span></span>
            <span className="tile-label">{t.label}</span>
          </button>
        ))}
      </div>
      {tab === 'console' && (errors.length
        ? <ul className="log mono">{errors.map((e, i) => <li key={i}><span className="log-kind">{e.kind === 'uncaught' ? 'Uncaught' : 'Error'}</span><span>{e.text}</span></li>)}</ul>
        : <p className="empty"><I.CheckCircle className="mark tone-success" width={14} height={14} /> No errors in the browser console during the run.</p>)}
      {tab === 'network' && (requests.length
        ? <ul className="log mono">{requests.map((q, i) => <li key={i}><span className="log-kind">{q.status}</span><span>{q.method} {shortUrl(q.url, 80)}</span></li>)}</ul>
        : <p className="empty"><I.CheckCircle className="mark tone-success" width={14} height={14} /> Every request the page made succeeded.</p>)}
      {tab === 'skipped' && (notTested.length
        ? <ul className="log">{notTested.map((n, i) => <li key={i}><RichText text={`**${n.what}**: ${n.why}`} /></li>)}</ul>
        : <p className="empty">Everything in scope was exercised.</p>)}
    </div>
  );
}

function History({ runs, current, onOpen }) {
  return (
    <section className="history">
      <div className="section-title"><h3>History</h3><span className="help">{runs.length} runs</span></div>
      <ul className="card list">
        {runs.map((r) => {
          const v = verdictOf(r);
          const counts = r.counts || {};
          return (
            <li key={r.id}>
              <button className={`history-row ${r.id === current ? 'on' : ''}`} onClick={() => onOpen(r.id)}>
                <span className="mini-bar" aria-hidden="true">
                  {['passed', 'overridden', 'failed', 'could_not_verify', 'not_tested', 'pending'].flatMap((k) =>
                    Array.from({ length: counts[k] || 0 }, (_, i) => <i key={`${k}${i}`} className={`tone-${STATUS[k].tone}`} />))}
                </span>
                <span className={`history-verdict tone-${v.tone}`}>{v.label}{r.outdated ? ' (outdated)' : ''}</span>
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

export function StatusMark({ tone, spinning = false, size = 16 }) {
  if (spinning) return <span className="spinner" style={{ width: size, height: size }} aria-hidden="true" />;
  const Icon = {
    success: I.CheckCircle, danger: I.CrossCircle, warning: I.WarnCircle,
    discovery: I.CheckCircle, information: I.InfoCircle,
  }[tone] || I.EmptyCircle;
  return <Icon className={`mark tone-${tone}`} width={size} height={size} />;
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
  return (
    <div className="card skeleton" aria-label="Loading TestNinja">
      <div className="sk-ring" />
      <div className="sk-lines"><div className="sk w40" /><div className="sk w80" /><div className="sk w60" /></div>
    </div>
  );
}
