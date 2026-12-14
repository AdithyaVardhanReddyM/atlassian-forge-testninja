// TestNinja settings (Jira admin page): saved test accounts.
//
// Each account is a role the agent can sign in as. Passwords are write-only: the form sends a
// new one when typed, and the page only ever learns whether one is stored. "Test my login" runs
// a one-step sign-in check in a real browser and shows when sign-in last worked.
import React, { useCallback, useEffect, useState } from 'react';
import { checkAccount, deleteAccount, listAccounts, listProjects, loadSample, saveAccount } from './api.js';
import { router } from '@forge/bridge';
import RichText, { shortUrl } from './RichText.jsx';
import * as I from './icons.jsx';

const ago = (iso) => {
  if (!iso) return null;
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return 'just now';
  if (m < 60) return `${m} min ago`;
  if (m < 48 * 60) return `${Math.round(m / 60)} h ago`;
  return `${Math.round(m / 1440)} days ago`;
};

export default function Settings() {
  const [accounts, setAccounts] = useState(null);
  const [editing, setEditing] = useState(null); // account object, or {} for a new one
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setAccounts((await listAccounts()).accounts); setError(null); } catch (e) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  // While a login check runs, refresh every 3 s.
  const checking = accounts?.some((a) => a.checking);
  useEffect(() => {
    if (!checking) return undefined;
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [checking, load]);

  const act = async (fn) => {
    setBusy(true);
    try { const res = await fn(); if (res?.accounts) setAccounts(res.accounts); setError(null); return true; } catch (e) { setError(e.message); return false; } finally { setBusy(false); }
  };

  return (
    <div className="tn settings">
      <header className="set-head">
        <div>
          <div className="eyebrow">TestNinja settings</div>
          <h1 className="display big">Test accounts</h1>
          <p className="muted-p">The agent signs in as one of these before it tests. Passwords are encrypted, are only given to the browser for the length of a run, and are never shown again, here or in recordings.</p>
        </div>
        {!editing && <button className="btn-primary" onClick={() => setEditing({})}><span className="plus">+</span> Add account</button>}
      </header>

      {error && <div className="notice danger"><div className="notice-head"><strong>That did not work</strong><button className="btn-link small" onClick={() => setError(null)}>Dismiss</button></div><RichText text={error} /></div>}

      {editing && (
        <AccountForm account={editing} busy={busy} onCancel={() => setEditing(null)}
          onSave={async (a) => { if (await act(() => saveAccount(a))) setEditing(null); }} />
      )}

      {accounts === null && !error && <div className="skeleton"><div className="sk sk-band" /><div className="sk sk-line w75" /></div>}
      {accounts?.length === 0 && !editing && (
        <div className="empty-state">
          <div className="empty-mark"><I.Spark /></div>
          <h3 className="display">No test accounts yet</h3>
          <p className="muted-p">Add one if your app needs a sign-in. Without an account, TestNinja tests only what a signed-out visitor can see, and reports anything behind a login as <q className="rt-quote">could not verify</q>.</p>
          <button className="btn-primary" onClick={() => setEditing({})}>Add the first account</button>
        </div>
      )}

      <SampleProject onLoaded={setAccounts} />

      <ul className="accounts">
        {accounts?.map((a, i) => (
          <li key={a.id} className="account" style={{ '--i': i }}>
            <div className="acc-avatar" aria-hidden="true">{a.label.slice(0, 1).toUpperCase()}</div>
            <div className="acc-main">
              <div className="acc-title">
                <strong>{a.label}</strong>
                {a.isDefault && <span className="tag discovery">Default</span>}
              </div>
              <div className="acc-user mono">{a.username}{a.hasPassword ? ' · ••••••••' : ' · no password'}</div>
              {a.loginUrl && <div className="acc-url"><I.Globe /> {shortUrl(a.loginUrl, 50)}</div>}
              <LoginStatus a={a} />
            </div>
            <div className="acc-actions">
              <button className="btn" disabled={busy || a.checking} onClick={() => act(() => checkAccount(a.id))}>
                {a.checking ? <><span className="spin" /> Signing in…</> : <><I.Play /> Test my login</>}
              </button>
              <button className="icon-btn" title="Edit" onClick={() => setEditing(a)}><I.Pencil /></button>
              <button className="icon-btn danger" title="Delete" disabled={busy}
                onClick={() => { if (window.confirm(`Delete the "${a.label}" test account? Runs that used it keep their results.`)) act(() => deleteAccount(a.id)); }}>
                <I.Cross />
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function LoginStatus({ a }) {
  if (a.checking) return <div className="acc-status live"><span className="pulse" /> Signing in with a real browser…</div>;
  if (a.lastLoginError && (!a.lastLoginOkAt || new Date(a.lastCheckedAt) > new Date(a.lastLoginOkAt))) {
    return <div className="acc-status bad"><I.Alert /> <span>Sign-in failed {ago(a.lastCheckedAt)}: <RichText text={a.lastLoginError} /></span></div>;
  }
  if (a.lastLoginOkAt) return <div className="acc-status ok"><I.Check /> Sign-in worked {ago(a.lastLoginOkAt)}</div>;
  return <div className="acc-status"><I.Clock /> Not checked yet</div>;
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
    <form className="acc-form card" onSubmit={(e) => { e.preventDefault(); if (valid) onSave({ id: account.id, ...f, password: f.password || null }); }}>
      <div className="eyebrow">{isNew ? 'New test account' : `Edit ${account.label}`}</div>
      <div className="form-grid">
        <label><span>Role name</span><input className="field-input" value={f.label} onChange={set('label')} placeholder="Reviewer, Admin, Free plan user…" autoFocus /></label>
        <label><span>Username or email</span><input className="field-input" value={f.username} onChange={set('username')} placeholder="qa+reviewer@yourcompany.com" autoComplete="off" /></label>
        <label><span>Password</span><input className="field-input" type="password" value={f.password} onChange={set('password')} autoComplete="new-password"
          placeholder={account.hasPassword ? 'Saved. Type to replace it' : 'Stored encrypted, never shown again'} /></label>
        <label><span>Sign-in address <em>(optional)</em></span><input className="field-input" value={f.loginUrl} onChange={set('loginUrl')} placeholder="https://app.example.com/login" /></label>
        <label className="wide"><span>Notes for the agent <em>(optional)</em></span><textarea className="field-input" rows={2} value={f.notes} onChange={set('notes')} placeholder="For example: use the “Sign in with email” link, not SSO. Accept the cookie banner." /></label>
      </div>
      <label className="check-row"><input type="checkbox" checked={f.isDefault} onChange={set('isDefault')} /> Use this account by default for new runs</label>
      <div className="row-gap">
        <button className="btn-primary" type="submit" disabled={!valid || busy}>{busy ? 'Saving…' : isNew ? 'Save account' : 'Save changes'}</button>
        <button className="btn ghost" type="button" onClick={onCancel}>Cancel</button>
        <span className="hint">Use a dedicated test user, never a real person’s account.</span>
      </div>
    </form>
  );
}

// One click: the Ninja Tasks demo app's test account plus three seeded tickets, so there is
// something real to test straight away (one passes, one has a bug, one is behind a flag).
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
    <section className="sample">
      <div className="sample-art" aria-hidden="true"><span>1</span><span className="bad">2</span><span className="warn">3</span></div>
      <div className="sample-body">
        <div className="eyebrow">Try it on a demo app</div>
        <h3 className="display">Load the sample project</h3>
        <p className="muted-p">Adds the <strong>Ninja Tasks</strong> demo app&rsquo;s test account and three tickets: one that passes, one with a real bug, and one blocked by a feature flag.</p>
        {state.phase === 'done' ? (
          <div className="sample-done">
            {state.tickets.map((t) => (
              <button key={t.key} className="chip" onClick={() => router.open(`/browse/${t.key}`).catch(() => {})}>
                <I.Check /> {t.key} · {t.summary}
              </button>
            ))}
          </div>
        ) : (
          <div className="row-gap">
            {projects.length > 0 && (
              <div className="select-wrap small"><I.Frames />
                <select className="field-input bare" value={project} onChange={(e) => setProject(e.target.value)} aria-label="Project for the sample tickets">
                  {projects.map((p) => <option key={p.key} value={p.key}>{p.name} ({p.key})</option>)}
                </select>
              </div>
            )}
            <button className="btn-primary" disabled={!project || state.phase === 'loading'} onClick={load}>
              {state.phase === 'loading' ? <><span className="spin" /> Loading…</> : 'Load sample project'}
            </button>
          </div>
        )}
        {state.phase === 'error' && <p className="sample-error"><RichText text={state.error} /></p>}
      </div>
    </section>
  );
}
