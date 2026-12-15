// Previews (TestNinja settings): where TestNinja finds each pull request's running app, and how
// the browser gets in. Works for any hosting.
//
// - Your app's addresses: the team's own hosts. Links on them are trusted, they decide which
//   preview is tested when a commit has several, and test passwords are typed only there (and
//   on each test account's sign-in address).
// - The TestNinja step: one step after the team's deploy tells TestNinja where the commit runs.
//   Its key is shown once; only a hint is kept.
// - Address rules: build a preview's address from the pull request when nothing reports it.
// - Preview access: secrets that get past a preview's protection, sent only to their addresses.
// - Check my setup: where the latest open pull requests would be tested, and whether the
//   browser can get in.
import React, { useEffect, useState } from 'react';
import { checkPreviews, createReportKey, deleteAccess, deleteRule, getPreviews, saveAccess, saveAddresses, saveRule } from './api.js';
import RichText, { shortUrl } from './RichText.jsx';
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

const SOURCE = {
  pipeline: 'reported by your pipeline', vercel: 'from Vercel', build_status: 'from the commit’s build status',
  address_rule: 'from your address rule', comment: 'from a comment', description: 'from the description',
};
const KIND = { vercel: 'Vercel protection bypass', basic: 'Username and password', header: 'Header' };

// Copy text from inside the Jira iframe: the clipboard API may be blocked there, so fall back to
// selecting the text and asking the browser to copy it.
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch { ok = false; }
    document.body.removeChild(area);
    return ok;
  }
}

function CopyButton({ text, label = 'Copy' }) {
  const [state, setState] = useState(null);
  const copy = async () => {
    setState((await copyText(text)) ? 'Copied' : 'Select and copy');
    setTimeout(() => setState(null), 2000);
  };
  return <button type="button" className="button small" onClick={copy}>{state || label}</button>;
}

export default function Previews() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [newKey, setNewKey] = useState(null);

  useEffect(() => { getPreviews().then(setData).catch((e) => setError(e.message)); }, []);

  // Runs one call; keeps the newest settings or shows the error. Returns whether it worked.
  const act = async (fn) => {
    setBusy(true);
    try {
      const res = await fn();
      setData(res);
      if (res.newKey) setNewKey(res.newKey);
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
    <section className="section">
      <div className="section-head">
        <div>
          <h2>Previews</h2>
          <p>Where TestNinja finds the running app for each pull request, on any hosting, and how it gets in.</p>
        </div>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      <div className="box">
        {data === null && !error && <div className="empty-box"><span className="spinner" /></div>}
        {data && (
          <>
            <Addresses data={data} busy={busy} act={act} />
            <PipelineStep data={data} busy={busy} act={act} newKey={newKey} onHideKey={() => setNewKey(null)} />
            <Rules data={data} busy={busy} act={act} />
            <Access data={data} busy={busy} act={act} />
            <CheckSetup />
          </>
        )}
      </div>
    </section>
  );
}

function Part({ title, help, children }) {
  return (
    <div className="part">
      <div className="part-head">
        <h3>{title}</h3>
        {help && <p>{help}</p>}
      </div>
      {children}
    </div>
  );
}

function Addresses({ data, busy, act }) {
  const [text, setText] = useState('');
  const add = async (e) => {
    e.preventDefault();
    const value = text.trim();
    if (value && await act(() => saveAddresses([...data.addresses, value]))) setText('');
  };
  return (
    <Part title="Your app’s addresses"
      help="Hosts where your previews, staging and sign-in pages live. TestNinja trusts preview links on these, tests the first match when a commit has several previews, and types test passwords only here and on each account’s sign-in address.">
      {data.addresses.length > 0 && (
        <ul className="addr-list">
          {data.addresses.map((a) => (
            <li key={a} className="addr">
              <span className="mono">{a}</span>
              <button type="button" className="addr-remove" aria-label={`Remove ${a}`} title="Remove" disabled={busy}
                onClick={() => act(() => saveAddresses(data.addresses.filter((x) => x !== a)))}>×</button>
            </li>
          ))}
        </ul>
      )}
      <form className="inline-form" onSubmit={add}>
        <input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="*.preview.acme.com" aria-label="Address to add" />
        <button className="button" type="submit" disabled={!text.trim() || busy}><I.Plus /> Add</button>
      </form>
      <span className="help">On shared hosts, include your project’s part of the name, such as <span className="mono">my-app-*.vercel.app</span>: anyone can publish a site on vercel.app.</span>
    </Part>
  );
}

const STEP_TABS = { bitbucket: 'Bitbucket Pipelines', other: 'Any other CI' };

function snippet(tab, url) {
  if (tab === 'bitbucket') {
    return [
      '# bitbucket-pipelines.yml: add after the commands that deploy the preview',
      '- >-',
      `  curl -sS -X POST "${url}"`,
      '  -H "Authorization: Bearer $TESTNINJA_KEY" -H "Content-Type: application/json"',
      '  -d "{\\"url\\": \\"https://pr-$BITBUCKET_PR_ID.preview.acme.com\\",',
      '  \\"commit\\": \\"$BITBUCKET_COMMIT\\", \\"repository\\": \\"$BITBUCKET_REPO_FULL_NAME\\",',
      '  \\"workspaceUuid\\": \\"$BITBUCKET_REPO_OWNER_UUID\\"}"',
      '  || true',
    ].join('\n');
  }
  return [
    `curl -sS -X POST "${url}" \\`,
    '  -H "Authorization: Bearer $TESTNINJA_KEY" \\',
    '  -H "Content-Type: application/json" \\',
    '  -d \'{"url": "https://qa2.acme.com", "commit": "<deployed commit hash>",',
    '       "repository": "<workspace>/<repository>", "environment": "qa2"}\'',
  ].join('\n');
}

function PipelineStep({ data, busy, act, newKey, onHideKey }) {
  const [tab, setTab] = useState('bitbucket');
  const replace = () => {
    if (!data.key || window.confirm('Replace the key? Pipelines using the current key stop reporting until they have the new one.')) {
      act(createReportKey);
    }
  };
  const code = snippet(tab, data.reportUrl);
  return (
    <Part title="TestNinja step in your pipeline"
      help="For any hosting: your own servers, Kubernetes, AWS, a shared QA server. One step after your deploy tells TestNinja which commit now runs at which address, and TestNinja tests the pull request with that commit there.">
      {newKey && (
        <div className="key-box">
          <div className="key-row">
            <input className="input mono" readOnly value={newKey} onFocus={(e) => e.target.select()} aria-label="New key" />
            <CopyButton text={newKey} />
            <button type="button" className="button subtle small" onClick={onHideKey}>Done</button>
          </div>
          <span className="help tone-warning">Copy it now: TestNinja won’t show it again. Add it to Bitbucket as a secured workspace variable named <span className="mono">TESTNINJA_KEY</span> (Workspace settings, Workspace variables).</span>
        </div>
      )}
      <div className="key-status">
        {data.key
          ? <span><I.Shield /> Key ending <span className="mono">…{data.key.hint}</span>, created {ago(data.key.createdAt)}{data.key.lastUsedAt ? `, last used ${ago(data.key.lastUsedAt)}` : ', not used yet'}</span>
          : <span>No key yet. Pipelines send it so TestNinja knows the report is yours.</span>}
        <button type="button" className={`button small ${data.key ? '' : 'primary'}`} disabled={busy} onClick={replace}>{data.key ? 'Replace key' : 'Create key'}</button>
      </div>
      <div className="segmented" role="tablist">
        {Object.entries(STEP_TABS).map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      <div className="code-wrap">
        <pre className="code"><code>{code}</code></pre>
        <div className="code-copy"><CopyButton text={code} /></div>
      </div>
      <span className="help">
        {tab === 'bitbucket'
          ? 'Change the address to wherever your deploy put this commit. BITBUCKET_PR_ID is set in pull-request pipelines. The step never fails your build.'
          : 'Send it after each deploy, including deploys to a shared server: TestNinja then never tests a commit at an address that has moved on to another one.'}
      </span>
    </Part>
  );
}

function Rules({ data, busy, act }) {
  const [form, setForm] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    if (await act(() => saveRule({ repository: form.repository || null, template: form.template.trim(), versionPath: form.versionPath.trim() || null }))) setForm(null);
  };
  return (
    <Part title="Address rules"
      help="When nothing reports a preview, build its address from the pull request. TestNinja waits for the commit’s builds to pass, and for the version page to show the commit when you set one.">
      {data.rules.length > 0 && (
        <ul className="rows rule-rows">
          {data.rules.map((r) => (
            <li key={r.id} className="rule">
              <div className="account-main">
                <span className="mono rule-template">{r.template}</span>
                <div className="account-sub">
                  <span><I.Branch /> {r.repository || 'All repositories'}</span>
                  {r.versionPath ? <span>Checks <span className="mono">{r.versionPath}</span> shows the commit</span> : <span>No version page</span>}
                </div>
              </div>
              <button className="button subtle square" title="Delete" aria-label={`Delete rule ${r.template}`} disabled={busy}
                onClick={() => act(() => deleteRule(r.id))}><I.Trash /></button>
            </li>
          ))}
        </ul>
      )}
      {form ? (
        <form className="form sub-form" onSubmit={save}>
          <div className="form-grid">
            <label className="field wide"><span className="label">Preview address</span>
              <input className="input mono" value={form.template} onChange={set('template')} placeholder="https://pr-{pr}.preview.acme.com" autoFocus /></label>
            <label className="field"><span className="label">Repository</span>
              <select className="input" value={form.repository} onChange={set('repository')}>
                <option value="">All repositories</option>
                {data.repositories.map((r) => <option key={r} value={r}>{r}</option>)}
              </select></label>
            <label className="field"><span className="label">Version page <span className="optional">(optional)</span></span>
              <input className="input mono" value={form.versionPath} onChange={set('versionPath')} placeholder="/version.json" /></label>
          </div>
          <span className="help">Placeholders: <span className="mono">{'{pr}'}</span> pull request number, <span className="mono">{'{branch}'}</span> branch name as a slug, <span className="mono">{'{commit}'}</span> and <span className="mono">{'{short}'}</span> the commit, <span className="mono">{'{repo}'}</span> the repository’s name. A version page is a path on the preview whose text includes the running commit.</span>
          <div className="form-foot">
            <button className="button primary" type="submit" disabled={!form.template.trim() || busy}>{busy ? 'Saving…' : 'Save rule'}</button>
            <button className="button subtle" type="button" onClick={() => setForm(null)}>Cancel</button>
          </div>
        </form>
      ) : (
        <div><button type="button" className="button" onClick={() => setForm({ repository: '', template: '', versionPath: '' })}><I.Plus /> Add rule</button></div>
      )}
    </Part>
  );
}

function Access({ data, busy, act }) {
  const [form, setForm] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const valid = form && form.addresses.trim() && form.secret.trim() && (form.kind === 'vercel' || form.name.trim());
  const save = async (e) => {
    e.preventDefault();
    if (valid && await act(() => saveAccess({ addresses: form.addresses.trim(), kind: form.kind, name: form.name.trim() || null, secret: form.secret }))) setForm(null);
  };
  return (
    <Part title="Preview access"
      help="Get the browser past protection on your previews: Vercel’s login, a password, or a service token. Each secret is encrypted and sent only to the addresses it’s saved for.">
      {data.access.length > 0 && (
        <ul className="rows rule-rows">
          {data.access.map((a) => (
            <li key={a.id} className="rule">
              <div className="account-main">
                <span className="account-title">{KIND[a.kind] || a.kind}{a.kind !== 'vercel' && a.name && <span className="mono access-name">{a.name}</span>}</span>
                <div className="account-sub"><span><I.Globe /> <span className="mono">{a.addresses}</span></span><span>Added {ago(a.createdAt)}</span></div>
              </div>
              <button className="button subtle square" title="Delete" aria-label={`Delete ${KIND[a.kind]} for ${a.addresses}`} disabled={busy}
                onClick={() => act(() => deleteAccess(a.id))}><I.Trash /></button>
            </li>
          ))}
        </ul>
      )}
      {form ? (
        <form className="form sub-form" onSubmit={save}>
          <div className="form-grid">
            <label className="field"><span className="label">Type</span>
              <select className="input" value={form.kind} onChange={set('kind')}>
                {Object.entries(KIND).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select></label>
            <label className="field"><span className="label">For addresses</span>
              <input className="input mono" value={form.addresses} onChange={set('addresses')} placeholder={form.kind === 'vercel' ? 'my-app-*.vercel.app' : '*.preview.acme.com'} /></label>
            {form.kind !== 'vercel' && (
              <label className="field"><span className="label">{form.kind === 'basic' ? 'Username' : 'Header name'}</span>
                <input className="input mono" value={form.name} onChange={set('name')} autoComplete="off" placeholder={form.kind === 'basic' ? 'preview' : 'CF-Access-Client-Secret'} /></label>
            )}
            <label className="field"><span className="label">{form.kind === 'vercel' ? 'Bypass secret' : form.kind === 'basic' ? 'Password' : 'Header value'}</span>
              <input className="input" type="password" value={form.secret} onChange={set('secret')} autoComplete="new-password" /></label>
          </div>
          <span className="help">
            {form.kind === 'vercel' && 'In Vercel: project Settings, Deployment Protection, Protection Bypass for Automation. TestNinja sends it as the x-vercel-protection-bypass header.'}
            {form.kind === 'basic' && 'For previews that ask for a username and password before the app loads (HTTP basic authentication).'}
            {form.kind === 'header' && 'Any header the protection checks. For Cloudflare Access, add two entries: CF-Access-Client-Id and CF-Access-Client-Secret.'}
          </span>
          <div className="form-foot">
            <button className="button primary" type="submit" disabled={!valid || busy}>{busy ? 'Saving…' : 'Save'}</button>
            <button className="button subtle" type="button" onClick={() => setForm(null)}>Cancel</button>
          </div>
        </form>
      ) : (
        <div><button type="button" className="button" onClick={() => setForm({ kind: 'vercel', addresses: '', name: '', secret: '' })}><I.Plus /> Add access</button></div>
      )}
    </Part>
  );
}

function CheckSetup() {
  const [state, setState] = useState({ phase: 'idle' });
  const run = async () => {
    setState({ phase: 'checking' });
    try {
      setState({ phase: 'done', prs: (await checkPreviews()).pullRequests });
    } catch (e) {
      setState({ phase: 'error', error: e.message });
    }
  };
  return (
    <Part title="Check my setup" help="See where TestNinja would test your latest open pull requests, and whether the browser can get in. Nothing is changed and no run starts.">
      <div>
        <button type="button" className="button" disabled={state.phase === 'checking'} onClick={run}>
          {state.phase === 'checking' ? <><span className="spinner small" /> Checking</> : state.phase === 'done' ? 'Check again' : 'Check open pull requests'}
        </button>
      </div>
      {state.phase === 'error' && <Message tone="danger" title="Could not check">{state.error}</Message>}
      {state.phase === 'done' && state.prs.length === 0 && <p className="help">No open pull requests yet. Open one in a connected Bitbucket workspace, then check again.</p>}
      {state.phase === 'done' && state.prs.length > 0 && (
        <ul className="check-list">
          {state.prs.map((p) => {
            const tone = !p.preview ? 'warning' : p.reachable === false ? 'danger' : 'success';
            return (
              <li key={`${p.repo}#${p.number}`}>
                <StatusMark tone={tone} size={16} />
                <div className="check-main">
                  <span className="check-title"><span className="pr-number">#{p.number}</span> {p.title} <span className="help">{p.repo}</span></span>
                  {p.preview && (
                    <span className="check-line">Tests at <span className="mono">{shortUrl(p.preview, 56)}</span> ({SOURCE[p.source] || p.source}){p.reachable ? ', and the browser can get in.' : '.'}</span>
                  )}
                  {p.problem && <span className="check-line tone-danger"><RichText text={p.problem} /></span>}
                  {p.note && <span className="check-line"><RichText text={p.note} /></span>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Part>
  );
}
