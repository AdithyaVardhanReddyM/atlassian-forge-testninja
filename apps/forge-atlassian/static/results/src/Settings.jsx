// TestNinja settings (Jira admin page).
//
// Test accounts: roles the agent can sign in as. Passwords are write-only: the form sends a new
// one when typed, and the page only ever learns whether one is stored. "Test login" runs a
// one-step sign-in check in a real browser and records when sign-in last worked.
// Sample project: one click adds the Ninja Tasks demo account and three seeded tickets.
import React, { useCallback, useEffect, useState } from 'react';
import { router } from '@forge/bridge';
import { checkAccount, connectVercel, deleteAccount, disconnectVercel, getVercel, linkWorkspace, listAccounts, listProjects, listWorkspaces, loadSample, saveAccount, setSelfApproval } from './api.js';
import RichText, { shortUrl } from './RichText.jsx';
import Previews from './Previews.jsx';
import { Message, StatusMark } from './App.jsx';
import * as I from './icons.jsx';

const ago = (iso) => {
  if (!iso) return null;
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return 'just now';
  if (m < 60) return `${m} min ago`;
  if (m < 48 * 60) return `${Math.round(m / 60)} h ago`;
  return `${Math.round(m / 1440)} days ago`;
};
const initials = (label) => label.split(/\s+/).map((w) => w[0]).join('').slice(0, 2).toUpperCase();
// Stable colour per account, from Jira's avatar palette.
const AVATAR = ['#1f845a', '#0c66e4', '#6e5dc6', '#c4420a', '#ae2e24', '#206a83', '#5b7f24', '#943d73'];
const avatarColor = (label) => AVATAR[[...label].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7) % AVATAR.length];

export default function Settings() {
  const [accounts, setAccounts] = useState(null);
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setAccounts((await listAccounts()).accounts); setError(null); } catch (e) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const checking = accounts?.some((a) => a.checking);
  useEffect(() => {
    if (!checking) return undefined;
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [checking, load]);

  const act = async (fn) => {
    setBusy(true);
    try {
      const res = await fn();
      if (res?.accounts) setAccounts(res.accounts);
      setError(null);
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="tn settings">
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      <section className="section">
        <div className="section-head">
          <div>
            <h2>Test accounts</h2>
            <p>Passwords are encrypted, given to the browser only while a run is in progress, and never shown again.</p>
          </div>
          {!editing && <button className="button primary" onClick={() => setEditing({})}><I.Plus /> Add account</button>}
        </div>

        {editing && (
          <div className="box padded">
            <AccountForm account={editing} busy={busy} onCancel={() => setEditing(null)}
              onSave={async (a) => { if (await act(() => saveAccount(a))) setEditing(null); }} />
          </div>
        )}

        <div className="box">
          {accounts === null && !error && <div className="empty-box"><span className="spinner" style={{ width: 16, height: 16, display: 'inline-block' }} /></div>}
          {accounts?.length === 0 && (
            <p className="empty-box">No test accounts yet. Without one, TestNinja only tests what a signed-out visitor can see.</p>
          )}
          {accounts?.length > 0 && (
            <ul className="rows">
              {accounts.map((a) => (
                <li key={a.id} className="account">
                  <div className="avatar" aria-hidden="true" style={{ background: avatarColor(a.label) }}>{initials(a.label)}</div>
                  <div className="account-main">
                    <div className="account-title">
                      {a.label}
                      {a.isDefault && <span className="lozenge">Default</span>}
                    </div>
                    <div className="account-sub">
                      <span className="mono">{a.username}</span>
                      {a.loginUrl && <span><I.Globe /> {shortUrl(a.loginUrl, 44)}</span>}
                      {!a.hasPassword && <span>No password saved</span>}
                    </div>
                    <LoginStatus a={a} />
                  </div>
                  <div className="account-actions">
                    <button className="button" disabled={busy || a.checking} onClick={() => act(() => checkAccount(a.id))}>
                      {a.checking ? 'Checking…' : 'Test login'}
                    </button>
                    <button className="button subtle square" title="Edit" aria-label={`Edit ${a.label}`} onClick={() => setEditing(a)}><I.Pencil /></button>
                    <button className="button subtle square" title="Delete" aria-label={`Delete ${a.label}`} disabled={busy}
                      onClick={() => { if (window.confirm(`Delete the “${a.label}” test account? Earlier runs keep their results.`)) act(() => deleteAccount(a.id)); }}>
                      <I.Trash />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      <Bitbucket />

      <Previews />

      <Vercel />

      <SampleProject onLoaded={setAccounts} />
    </div>
  );
}

function LoginStatus({ a }) {
  if (a.checking) return <div className="account-status"><span className="spinner" /> Signing in with a real browser…</div>;
  const failedLast = a.lastLoginError && (!a.lastLoginOkAt || new Date(a.lastCheckedAt) > new Date(a.lastLoginOkAt));
  if (failedLast) {
    return <div className="account-status tone-danger"><StatusMark tone="danger" size={14} /><span>Sign-in failed {ago(a.lastCheckedAt)}: <RichText text={a.lastLoginError} /></span></div>;
  }
  if (a.lastLoginOkAt) return <div className="account-status"><StatusMark tone="success" size={14} /> Sign-in worked {ago(a.lastLoginOkAt)}</div>;
  return <div className="account-status"><StatusMark tone="empty" size={14} /> Not checked yet</div>;
}

function AccountForm({ account, busy, onSave, onCancel }) {
  const isNew = !account.id;
  const [f, setF] = useState({
    label: account.label || '', loginUrl: account.loginUrl || '', username: account.username || '',
    password: '', notes: account.notes || '', isDefault: account.isDefault || false,
  });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });
  const valid = f.label.trim() && f.username.trim() && (!f.loginUrl || /^https?:\/\//.test(f.loginUrl));
  return (
    <form className="form" onSubmit={(e) => { e.preventDefault(); if (valid) onSave({ id: account.id, ...f, password: f.password || null }); }}>
      <div className="form-title">{isNew ? 'Add test account' : `Edit ${account.label}`}</div>
      <div className="form-grid">
        <label className="field"><span className="label">Role</span>
          <input className="input" value={f.label} onChange={set('label')} placeholder="For example: Reviewer" autoFocus /></label>
        <label className="field"><span className="label">Username or email</span>
          <input className="input" value={f.username} onChange={set('username')} placeholder="qa+reviewer@example.com" autoComplete="off" /></label>
        <label className="field"><span className="label">Password</span>
          <input className="input" type="password" value={f.password} onChange={set('password')} autoComplete="new-password"
            placeholder={account.hasPassword ? 'Saved. Type to replace' : ''} /></label>
        <label className="field"><span className="label">Sign-in address <span className="optional">(optional)</span></span>
          <input className="input" value={f.loginUrl} onChange={set('loginUrl')} placeholder="https://app.example.com/login" /></label>
        <label className="field wide"><span className="label">Notes for the agent <span className="optional">(optional)</span></span>
          <textarea className="input" rows={2} value={f.notes} onChange={set('notes')} placeholder="For example: use “Sign in with email”, not SSO" /></label>
      </div>
      <label className="check"><input type="checkbox" checked={f.isDefault} onChange={set('isDefault')} /> Use by default for new runs</label>
      <div className="form-foot">
        <button className="button primary" type="submit" disabled={!valid || busy}>{busy ? 'Saving…' : 'Save'}</button>
        <button className="button subtle" type="button" onClick={onCancel}>Cancel</button>
        <span className="help">Use a dedicated test user, never a real person’s account.</span>
      </div>
    </form>
  );
}

function SampleProject({ onLoaded }) {
  const [projects, setProjects] = useState([]);
  const [project, setProject] = useState('');
  const [state, setState] = useState({ phase: 'idle' });
  useEffect(() => {
    listProjects().then((r) => { setProjects(r.projects); setProject(r.projects[0]?.key || ''); }).catch(() => {});
  }, []);
  const load = async () => {
    setState({ phase: 'loading' });
    try {
      const r = await loadSample(project);
      onLoaded(r.accounts);
      setState({ phase: 'done', tickets: r.tickets });
    } catch (e) {
      setState({ phase: 'error', error: e.message });
    }
  };
  return (
    <section className="section">
      <div className="section-head"><div><h2>Sample project</h2><p>See TestNinja work end to end before pointing it at your own app.</p></div></div>
      <div className="box padded">
        <div className="sample">
          <div className="sample-text">
            <strong>Ninja Tasks demo app</strong>
            <span>Adds the demo app’s test account and three tickets, each built to show a different result.</span>
            <div className="sample-cards">
              {[
                ['Add tasks with a priority', 'success', 'All clear'],
                ['Search tasks by title', 'danger', 'Needs work'],
                ['Bulk-archive completed tasks', 'warning', 'Blocked'],
              ].map(([title, tone, verdict]) => (
                <div key={title} className="mini-card">
                  <span>{title}</span>
                  <span className={`pill ${tone}`} style={{ alignSelf: 'flex-start' }}>{verdict}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="sample-actions">
            {projects.length > 0 && (
              <select className="input" value={project} onChange={(e) => setProject(e.target.value)} aria-label="Project">
                {projects.map((p) => <option key={p.key} value={p.key}>{p.name} ({p.key})</option>)}
              </select>
            )}
            <button className="button primary" disabled={!project || state.phase === 'loading'} onClick={load}>
              {state.phase === 'loading' ? <><span className="spinner small light" /> Adding</> : state.phase === 'done' ? 'Add again' : 'Add sample project'}
            </button>
          </div>
        </div>
        {state.phase === 'done' && (
          <ul className="created">
            {state.tickets.map((t) => (
              <li key={t.key}>
                <StatusMark tone="success" size={14} />
                <a href={`/browse/${t.key}`} onClick={(e) => { e.preventDefault(); router.open(`/browse/${t.key}`).catch(() => {}); }}>{t.key}</a>
                <span>{t.summary}</span>
                {!t.new && <span className="help">already existed</span>}
              </li>
            ))}
          </ul>
        )}
        {state.phase === 'error' && <div style={{ marginTop: 12 }}><Message tone="danger" title="Could not add the sample">{state.error}</Message></div>}
      </div>
    </section>
  );
}

// Bitbucket workspaces where the TestNinja for Bitbucket app is installed. Linking one sends its
// pull requests to this Jira site: tested against their previews, approved on the work item,
// and gated by the TestNinja merge check.
function Bitbucket() {
  const [workspaces, setWorkspaces] = useState(null);
  const [selfApproval, setSelf] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const show = (r) => { setWorkspaces(r.workspaces); setSelf(!!r.allowSelfApproval); };
  useEffect(() => {
    listWorkspaces().then(show).catch((e) => setError(e.message));
  }, []);
  // Runs one call, shows its error if it fails, and keeps the newest list.
  const act = async (fn) => {
    setBusy(true);
    try { show(await fn()); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const toggle = (w) => act(() => linkWorkspace(w.installationId, !w.linked));
  return (
    <section className="section">
      <div className="section-head">
        <div>
          <h2>Bitbucket</h2>
          <p>Test every pull request automatically and block merges until the current commit is approved here.</p>
        </div>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      <div className="box">
        {workspaces === null && !error && <div className="empty-box"><span className="spinner" /></div>}
        {workspaces?.length === 0 && (
          <div className="empty-box">
            <p>No Bitbucket workspace has installed TestNinja for Bitbucket yet.</p>
            <p className="help" style={{ marginTop: 6 }}>Install it on your workspace, then come back here to connect it. Turn on custom merge checks in the workspace settings to block merges.</p>
          </div>
        )}
        {workspaces?.length > 0 && (
          <ul className="rows">
            {workspaces.map((w) => (
              <li key={w.installationId} className="workspace">
                <div className="workspace-icon" aria-hidden="true"><I.Branch /></div>
                <div className="account-main">
                  <div className="account-title">{w.name}{w.linked && <span className="lozenge">Connected</span>}</div>
                  <div className="account-sub"><span>Last event {ago(w.lastSeenAt)}</span></div>
                </div>
                <button className={`button ${w.linked ? '' : 'primary'}`} disabled={busy} onClick={() => toggle(w)}>
                  {w.linked ? 'Disconnect' : 'Connect'}
                </button>
              </li>
            ))}
          </ul>
        )}
        {workspaces?.some((w) => w.linked) && (
          <div className="box-foot">
            <label className="check">
              <input type="checkbox" checked={selfApproval} disabled={busy}
                onChange={(e) => act(() => setSelfApproval(e.target.checked))} />
              Let authors approve their own pull requests
            </label>
            <p className="help">For solo developers and small teams. The pull request and its merge check say when an author approved their own commit.</p>
          </div>
        )}
      </div>
    </section>
  );
}

// Vercel connection. On Bitbucket, Vercel's build status links to the deployment's page on the
// Vercel dashboard rather than to the preview, so TestNinja asks Vercel for the preview's own
// address with this token. The token is write-only: the page only ever sees the account name.
const VERCEL_TOKENS = 'https://vercel.com/account/settings/tokens';

function Vercel() {
  const [state, setState] = useState(null);
  const [token, setToken] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    getVercel().then(setState).catch((e) => setError(e.message));
  }, []);
  // Runs one call, shows its error if it fails, and keeps the newest connection state.
  const act = async (fn) => {
    setBusy(true);
    try { setState(await fn()); setToken(''); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const openTokens = (e) => { e.preventDefault(); router.open(VERCEL_TOKENS).catch(() => {}); };
  return (
    <section className="section">
      <div className="section-head">
        <div>
          <h2>Vercel</h2>
          <p>Find the preview for each pull request when Vercel builds it. Needed on Bitbucket, where Vercel’s build status links to its dashboard instead of the preview.</p>
        </div>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      <div className={`box${state?.connected ? '' : ' padded'}`}>
        {state === null && !error && <div className="empty-box"><span className="spinner" /></div>}
        {state?.connected && (
          <ul className="rows">
            <li className="workspace">
              <div className="workspace-icon vercel" aria-hidden="true"><I.Triangle /></div>
              <div className="account-main">
                <div className="account-title">{state.account}<span className="lozenge">Connected</span></div>
                <div className="account-sub"><span>Connected {ago(state.connectedAt)}. Used only to read deployments.</span></div>
              </div>
              <button className="button" disabled={busy} onClick={() => act(disconnectVercel)}>Disconnect</button>
            </li>
          </ul>
        )}
        {state && !state.connected && (
          <form className="token-form" onSubmit={(e) => { e.preventDefault(); if (token.trim()) act(() => connectVercel(token.trim())); }}>
            <label className="field"><span className="label">Vercel access token</span>
              <div className="row">
                <input className="input" type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" placeholder="Paste a token" />
                <button className="button primary" type="submit" disabled={!token.trim() || busy}>{busy ? 'Connecting…' : 'Connect'}</button>
              </div>
            </label>
            <span className="help">
              Create one in <a href={VERCEL_TOKENS} onClick={openTokens}>Vercel account settings → Tokens</a>, scoped to the team that deploys your previews. TestNinja stores it encrypted and only reads deployments.
            </span>
          </form>
        )}
      </div>
    </section>
  );
}
