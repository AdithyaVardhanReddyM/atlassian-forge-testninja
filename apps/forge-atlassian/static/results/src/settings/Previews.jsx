// Previews: where TestNinja finds each pull request's running app, on any hosting, and how the
// browser gets in.
//
// - Open pull requests: for each one, the route to a tested preview (pull request, preview found,
//   browser gets in), with the fix for the first step that fails. Runs when the tab opens.
//   Nothing changes and no run starts.
// - Report previews from your pipeline: one step after the team's deploy tells TestNinja where a
//   commit runs. The key is shown once; only a hint is kept.
// - Address rules: build a preview's address from the pull request when nothing reports it.
// - Trusted addresses: hosts where previews live (test passwords are typed only there).
// - Preview access: secrets that get past a preview's protection, sent only to their addresses.
import React, { useEffect, useRef, useState } from 'react';
import { FileCode2, KeyRound, Plus, RotateCw, ShieldCheck, Trash2, X } from 'lucide-react';
import { checkPreviews, createReportKey, deleteAccess, deleteRule, getPreviews, saveAccess, saveAddresses, saveRule } from '../api.js';
import RichText, { shortUrl } from '../RichText.jsx';
import { ago, cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Tooltip } from '@/components/ui/overlays';
import { CopyButton, Message, Skeleton, StatusMark } from '@/components/kit';
import { CardHead, InlineConfirm, SectionHead, StepTrack } from './parts.jsx';

const SOURCE = {
  pipeline: 'reported by your pipeline', vercel: 'from Vercel', build_status: 'from the commit’s build status',
  address_rule: 'from your address rule', comment: 'from a comment', description: 'from the description',
};
const KIND = { vercel: 'Vercel protection bypass', basic: 'Username and password', header: 'Header' };

export default function Previews({ active, checkRequest, onProblems }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [newKey, setNewKey] = useState(null);
  const [accessDraft, setAccessDraft] = useState(null);
  const accessRef = useRef(null);
  const stepRef = useRef(null);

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

  const fixAccess = (host) => {
    setAccessDraft({ kind: /vercel\.app/.test(host || '') ? 'vercel' : 'basic', addresses: host || '', name: '', secret: '' });
    accessRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };
  const fixStep = () => stepRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Previews">Where each pull request’s app runs, on any hosting, and how the browser gets in.</SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      <OpenPullRequests active={active} checkRequest={checkRequest} onProblems={onProblems} onFixAccess={fixAccess} onFixStep={fixStep} />
      {data === null && !error && <Skeleton className="h-[320px] rounded-[18px]" />}
      {data && (
        <>
          <div ref={stepRef} className="scroll-mt-4"><PipelineStep data={data} busy={busy} act={act} newKey={newKey} onHideKey={() => setNewKey(null)} /></div>
          {/* Two short settings side by side at the same height, then access secrets at full
              width, where their form's fields have room. */}
          <div className="grid gap-4 @3xl:grid-cols-2">
            <Rules data={data} busy={busy} act={act} />
            <Trusted data={data} busy={busy} act={act} />
          </div>
          <div ref={accessRef} className="scroll-mt-4">
            <Access data={data} busy={busy} act={act} draft={accessDraft} setDraft={setAccessDraft} />
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- open pull requests

function routeOf(p) {
  const found = p.preview ? 'done' : 'warning';
  const gets = !p.preview ? 'todo' : p.reachable === false ? 'failed' : p.reachable ? 'done' : 'todo';
  return [{ label: 'Pull request', state: 'done' }, { label: 'Preview found', state: found }, { label: 'Browser gets in', state: gets }];
}

function OpenPullRequests({ active, checkRequest, onProblems, onFixAccess, onFixStep }) {
  const [state, setState] = useState({ phase: 'idle' });
  const run = async () => {
    setState((s) => ({ ...s, phase: 'checking' }));
    try {
      const prs = (await checkPreviews()).pullRequests;
      setState({ phase: 'done', prs, at: new Date().toISOString() });
      onProblems?.(prs.filter((p) => !p.preview || p.reachable === false).length);
    } catch (e) {
      setState({ phase: 'error', error: e.message });
    }
  };
  // Check once the first time the tab opens, and again whenever "Check my setup" is pressed.
  const started = useRef(false);
  useEffect(() => {
    if (active && !started.current) { started.current = true; run(); }
  }, [active]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (checkRequest) run(); }, [checkRequest]); // eslint-disable-line react-hooks/exhaustive-deps

  const prs = state.prs || [];
  const ready = prs.filter((p) => p.preview && p.reachable).length;
  return (
    <Card className="overflow-hidden rounded-[18px]">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <CardHead title="Open pull requests">
          {state.phase === 'done' && prs.length > 0 ? `${ready} of ${prs.length} ready to test. Nothing changes and no run starts.` : 'Where TestNinja would test each one. Nothing changes and no run starts.'}
        </CardHead>
        <span className="flex items-center gap-2.5 text-[13px] text-muted">
          {state.at && <span>Checked {ago(state.at)}</span>}
          <Button size="sm" loading={state.phase === 'checking'} onClick={run}>{state.phase !== 'checking' && <RotateCw aria-hidden="true" />}{state.phase === 'checking' ? 'Checking' : 'Check again'}</Button>
        </span>
      </div>
      {state.phase === 'error' && <div className="border-t border-line p-4"><Message tone="danger" title="Could not check">{state.error}</Message></div>}
      {(state.phase === 'checking' && !state.prs) && <div className="border-t border-line p-5"><Skeleton className="h-12" /></div>}
      {state.phase === 'done' && prs.length === 0 && (
        <p className="m-0 border-t border-line px-5 py-4 text-[13px] text-fg-2">No open pull requests yet. Open one in a connected Bitbucket workspace or GitHub account, then check again.</p>
      )}
      {prs.length > 0 && (
        <>
          <div className="hidden grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_128px] gap-5 border-t border-line px-5 py-2.5 text-xs font-medium leading-[18px] text-muted @3xl:grid">
            <span>Pull request</span><span>Route to a tested preview</span><span />
          </div>
          <ul className="m-0 list-none divide-y divide-line border-t border-line p-0">
            {prs.map((p) => {
              const blocked = p.preview && p.reachable === false;
              const missing = !p.preview;
              let host = '';
              try { host = p.preview ? new URL(p.preview).host : ''; } catch { host = ''; }
              return (
                <li key={`${p.repo}#${p.number}`} className="grid items-center gap-x-5 gap-y-3 px-5 py-4 @3xl:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_128px]">
                  <span className="min-w-0">
                    <span className="block font-semibold"><span className="font-medium text-faint">#{p.number}</span> {p.title}</span>
                    <span className="text-xs text-muted">{p.repo}</span>
                  </span>
                  <span className="flex min-w-0 flex-col gap-2">
                    <StepTrack steps={routeOf(p)} labelsBelow />
                    <span className="text-[13px] leading-5 text-fg-2">
                      {p.preview && <>Tests at <span className="font-mono text-xs text-fg">{shortUrl(p.preview, 48)}</span>{SOURCE[p.source] ? `, ${SOURCE[p.source]}` : ''}.{p.reachable ? ' The browser gets in.' : ''} </>}
                      {p.problem && <RichText text={p.problem} className="inline [&_p]:inline" />}
                      {!p.problem && p.note && <RichText text={p.note} className="inline [&_p]:inline" />}
                    </span>
                  </span>
                  <span className="flex @3xl:justify-end">
                    {blocked && <Button size="sm" variant="primary" onClick={() => onFixAccess(host)}>Add access</Button>}
                    {missing && <Button size="sm" onClick={onFixStep}>Set up below</Button>}
                    {!blocked && !missing && <Badge tone="success">Ready</Badge>}
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- pipeline step

function snippet(tab, url) {
  if (tab === 'bitbucket') {
    return [
      '- >-',
      `  curl -sS -X POST "${url}"`,
      '  -H "Authorization: Bearer $TESTNINJA_KEY" -H "Content-Type: application/json"',
      '  -d "{\\"url\\": \\"https://pr-$BITBUCKET_PR_ID.preview.acme.com\\",',
      '  \\"commit\\": \\"$BITBUCKET_COMMIT\\", \\"repository\\": \\"$BITBUCKET_REPO_FULL_NAME\\",',
      '  \\"workspaceUuid\\": \\"$BITBUCKET_REPO_OWNER_UUID\\"}"',
      '  || true',
    ].join('\n');
  }
  if (tab === 'github') {
    return [
      '- name: Tell TestNinja where this commit runs',
      '  run: >-',
      `    curl -sS -X POST "${url}"`,
      '    -H "Authorization: Bearer $TESTNINJA_KEY" -H "Content-Type: application/json"',
      '    -d "{\\"url\\": \\"https://pr-${{ github.event.number }}.preview.acme.com\\",',
      '    \\"commit\\": \\"${{ github.event.pull_request.head.sha || github.sha }}\\",',
      '    \\"repository\\": \\"${{ github.repository }}\\", \\"host\\": \\"github\\"}"',
      '    || true',
      '  env:',
      '    TESTNINJA_KEY: ${{ secrets.TESTNINJA_KEY }}',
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

// Light syntax colouring: strings in orange, $VARIABLES in green. Built as React elements.
function Code({ text }) {
  const parts = text.split(/(\$[A-Z_]+|https?:\/\/[^"\s\\]+)/g);
  return parts.map((t, i) => (/^\$[A-Z_]+$/.test(t) ? <span key={i} className="text-[#8fd3b6]">{t}</span>
    : /^https?:/.test(t) ? <span key={i} className="text-[#ffb38a]">{t}</span> : t));
}

function PipelineStep({ data, busy, act, newKey, onHideKey }) {
  const [tab, setTab] = useState('bitbucket');
  const [replacing, setReplacing] = useState(false);
  const code = snippet(tab, data.reportUrl);
  const used = !!data.key?.lastUsedAt;
  const steps = [
    { title: 'Create a key', done: !!data.key },
    { title: { bitbucket: 'Save it in Bitbucket', github: 'Save it in GitHub' }[tab] || 'Save it in your CI', done: used },
    { title: 'Add this step after your deploy', done: used },
  ];
  const current = steps.findIndex((s) => !s.done);

  return (
    <Card className="rounded-[18px] p-5">
      <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <CardHead title="Report previews from your pipeline">For any hosting: your own servers, Kubernetes, AWS, a shared QA box.</CardHead>
        <Segmented label="CI system" value={tab} onChange={setTab}
          options={[{ value: 'bitbucket', label: 'Bitbucket Pipelines' }, { value: 'github', label: 'GitHub Actions' }, { value: 'other', label: 'Any other CI' }]} />
      </div>
      <ol className="m-0 flex list-none flex-col p-0">
        {steps.map((s, i) => (
          <li key={s.title} className="flex gap-3.5">
            <span className="flex flex-col items-center">
              {s.done ? <StatusMark tone="success" size={24} />
                : <span className={cn('flex size-6 items-center justify-center rounded-full border-2 text-xs font-bold',
                  i === current ? 'border-accent text-accent-text' : 'border-line-strong text-muted')}>{i + 1}</span>}
              {i < steps.length - 1 && <span className="my-1 w-0.5 flex-1 rounded-full bg-line" />}
            </span>
            <div className={cn('min-w-0 flex-1', i < steps.length - 1 && 'pb-5')}>
              <div className="font-semibold">{s.title}</div>
              {i === 0 && (
                <div className="flex flex-col gap-2.5">
                  {newKey && (
                    <div className="mt-1.5 flex flex-col gap-2 rounded-xl border border-accent p-3">
                      <div className="flex gap-2">
                        <Input mono readOnly value={newKey} onFocus={(e) => e.target.select()} aria-label="New key" />
                        <CopyButton text={newKey} size="md" />
                        <Button variant="subtle" onClick={onHideKey}>Done</Button>
                      </div>
                      <p className="m-0 text-xs leading-[18px] text-warning-text">Copy it now: TestNinja won’t show it again.</p>
                    </div>
                  )}
                  {replacing ? (
                    <InlineConfirm confirmLabel="Replace key" busy={busy} onCancel={() => setReplacing(false)}
                      onConfirm={() => { setReplacing(false); act(createReportKey); }}>
                      Pipelines using the current key stop reporting until they have the new one.
                    </InlineConfirm>
                  ) : (
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-muted">
                      {data.key
                        ? <span>Key ending <span className="font-mono text-xs text-fg">{data.key.hint}</span>, created {ago(data.key.createdAt)}{data.key.lastUsedAt ? `, last used ${ago(data.key.lastUsedAt)}` : ', not used yet'}</span>
                        : <span>Pipelines send it so TestNinja knows the report is yours.</span>}
                      {data.key
                        ? <Button size="sm" variant="subtle" disabled={busy} onClick={() => setReplacing(true)}>Replace key</Button>
                        : <Button size="sm" variant="primary" loading={busy} onClick={() => act(createReportKey)}><KeyRound aria-hidden="true" />Create key</Button>}
                    </div>
                  )}
                </div>
              )}
              {i === 1 && (
                <div className="flex flex-wrap items-center gap-2 text-[13px] leading-6 text-muted">
                  As a secured variable named
                  <span className="inline-flex h-6 items-center gap-1 rounded-[7px] border border-line pl-2 font-mono text-xs text-fg">
                    TESTNINJA_KEY<CopyButton text="TESTNINJA_KEY" iconOnly variant="subtle" className="size-6 [&_svg]:size-3" label="Copy the variable name" />
                  </span>
                  {{ bitbucket: 'in Workspace settings, then Workspace variables.', github: 'in the repository’s or organization’s Settings, then Secrets and variables, Actions.' }[tab] || 'in your CI’s secret settings.'}
                </div>
              )}
              {i === 2 && (
                <div className="flex flex-col gap-2.5">
                  <p className="m-0 text-[13px] leading-5 text-muted">
                    {{ bitbucket: 'Change the address to wherever your deploy put this commit. BITBUCKET_PR_ID is set in pull-request pipelines. The step never fails your build.',
                      github: 'Add it to the job that deploys, after the deploy, and change the address to where it put this commit. A deploy job that declares an environment with a url already creates a GitHub deployment, which TestNinja reads without this step.' }[tab]
                      || 'Send it after every deploy, shared servers included, so TestNinja never tests a commit at an address that has moved on.'}
                  </p>
                  <div className="overflow-hidden rounded-xl bg-code">
                    <div className="flex items-center justify-between border-b border-white/10 py-2 pl-3.5 pr-2">
                      <span className="flex items-center gap-2 font-mono text-xs text-[#a3a2a1]"><FileCode2 className="size-3.5" aria-hidden="true" />{{ bitbucket: 'bitbucket-pipelines.yml', github: '.github/workflows/deploy.yml' }[tab] || 'deploy step'}</span>
                      <CopyButton text={code} className="h-7 border-white/15 bg-transparent text-white hover:bg-white/10" />
                    </div>
                    <pre className="m-0 overflow-x-auto px-4 py-3.5 font-mono [font-variant-ligatures:none] text-[12.5px] leading-5 text-[#e4e2e1]"><code><Code text={code} /></code></pre>
                  </div>
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

// ---------------------------------------------------------------- address rules

// The address a rule builds, for an example pull request.
function example(template, repository) {
  const repo = (repository || 'acme/my-app').split('/').pop();
  return template.replace(/\{pr\}/g, '42').replace(/\{branch\}/g, 'feature-login').replace(/\{commit\}/g, '3f9c2e1a7b4d')
    .replace(/\{short\}/g, '3f9c2e1').replace(/\{repo\}/g, repo);
}

function Template({ text }) {
  return (
    <span className="flex flex-wrap items-center gap-0.5 font-mono text-[13px]">
      {text.split(/(\{[a-z]+\})/g).filter(Boolean).map((t, i) => (/^\{[a-z]+\}$/.test(t)
        ? <span key={i} className="inline-flex h-[22px] items-center rounded-md border border-accent px-1.5 text-xs font-medium text-accent-text">{t.slice(1, -1)}</span>
        : <span key={i}>{t}</span>))}
    </span>
  );
}

function Rules({ data, busy, act }) {
  const [form, setForm] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    if (await act(() => saveRule({ repository: form.repository || null, template: form.template.trim(), versionPath: form.versionPath.trim() || null }))) setForm(null);
  };
  const repoOptions = [{ value: 'all', label: 'All repositories' }, ...data.repositories.map((r) => ({ value: r, label: r }))];
  return (
    <Card className="flex flex-col gap-3.5 rounded-[18px] p-5">
      <CardHead title="Address rules"
        action={!form && <Button size="sm" onClick={() => setForm({ repository: '', template: '', versionPath: '' })}><Plus aria-hidden="true" />Add rule</Button>}>
        When nothing reports a preview, build its address from the pull request.
      </CardHead>
      {data.rules.map((r) => (
        <div key={r.id} className="flex flex-col gap-2.5 rounded-xl border border-line px-3.5 py-3">
          <Template text={r.template} />
          <div className="flex flex-wrap items-center gap-x-2 text-[13px] text-muted">#42 becomes <span className="font-mono text-xs text-fg">{example(r.template, r.repository)}</span></div>
          <div className="flex items-center justify-between gap-2 border-t border-line pt-2.5 text-xs text-muted">
            <span>{r.repository || 'All repositories'}{r.versionPath ? `, waits for ${r.versionPath} to show the commit` : ''}</span>
            <Tooltip content="Delete rule">
              <Button variant="subtle" size="icon-sm" className="size-7" aria-label={`Delete rule ${r.template}`} disabled={busy} onClick={() => act(() => deleteRule(r.id))}><Trash2 /></Button>
            </Tooltip>
          </div>
        </div>
      ))}
      {!data.rules.length && !form && <p className="m-0 text-[13px] text-muted">No rules yet. Most teams don’t need one when Vercel or the pipeline step reports previews.</p>}
      {form && (
        <form onSubmit={save} className="flex flex-col gap-3.5 rounded-xl border border-line p-4">
          <Field label="Preview address" hint={form.template.trim() ? <>#42 becomes <span className="font-mono">{example(form.template.trim(), form.repository)}</span></> : 'Use {pr}, {branch}, {commit}, {short} or {repo}.'}>
            <Input mono value={form.template} onChange={set('template')} placeholder="https://pr-{pr}.preview.acme.com" autoFocus />
          </Field>
          <div className="grid gap-3.5 @2xl:grid-cols-2">
            <Field label="Repository">
              <Select value={form.repository || 'all'} onValueChange={(v) => setForm({ ...form, repository: v === 'all' ? '' : v })} options={repoOptions} />
            </Field>
            <Field label="Version page" optional hint="A path whose text includes the running commit.">
              <Input mono value={form.versionPath} onChange={set('versionPath')} placeholder="/version.json" />
            </Field>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="subtle" onClick={() => setForm(null)}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={!form.template.trim()} loading={busy}>Save rule</Button>
          </div>
        </form>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- trusted addresses and access

function Trusted({ data, busy, act }) {
  const [text, setText] = useState('');
  const add = async (e) => {
    e.preventDefault();
    const value = text.trim().replace(/^https?:\/\//, '').replace(/\/.*$/, '');
    if (value && await act(() => saveAddresses([...new Set([...data.addresses, value])]))) setText('');
  };

  return (
    <Card className="flex flex-col gap-3.5 rounded-[18px] p-5">
      <CardHead title="Trusted addresses">Test passwords are typed only on these hosts and on each account’s sign-in page.</CardHead>
      <form onSubmit={add} className="flex flex-wrap items-center gap-2 rounded-xl border border-line-strong p-1.5 focus-within:border-accent focus-within:ring-[3px] focus-within:ring-accent-ring">
        {data.addresses.map((a) => (
          <span key={a} className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line pl-2 font-mono text-xs">
            <ShieldCheck className="size-3 text-success-text" aria-hidden="true" />{a}
            <button type="button" aria-label={`Remove ${a}`} disabled={busy} onClick={() => act(() => saveAddresses(data.addresses.filter((x) => x !== a)))}
              className="flex size-6 items-center justify-center rounded-md border-0 bg-transparent text-muted hover:bg-muted-bg hover:text-fg"><X className="size-3" aria-hidden="true" /></button>
          </span>
        ))}
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={data.addresses.length ? 'Add a host' : '*.preview.acme.com'} aria-label="Add a trusted host"
          className="h-7 min-w-[140px] flex-1 border-0 bg-transparent px-1.5 font-mono text-[13px] text-fg outline-none placeholder:text-faint" />
      </form>
      <p className="m-0 text-xs leading-[18px] text-muted">Press Enter to add. On shared hosts, include your project’s part of the name, such as <span className="font-mono">my-app-*.vercel.app</span>: anyone can publish on vercel.app.</p>
    </Card>
  );
}

// ---------------------------------------------------------------- preview access

// Secrets that get a browser past a preview's protection, each sent only to its own addresses.
function Access({ data, busy, act, draft, setDraft }) {
  const set = (k) => (e) => setDraft({ ...draft, [k]: e.target.value });
  const valid = draft && draft.addresses.trim() && draft.secret.trim() && (draft.kind === 'vercel' || draft.name.trim());
  const saveDraft = async (e) => {
    e.preventDefault();
    if (valid && await act(() => saveAccess({ addresses: draft.addresses.trim(), kind: draft.kind, name: draft.name.trim() || null, secret: draft.secret }))) setDraft(null);
  };

  return (
    <Card className="flex flex-col gap-3.5 rounded-[18px] p-5">
      <CardHead title="Preview access"
        action={!draft && <Button size="sm" onClick={() => setDraft({ kind: 'vercel', addresses: '', name: '', secret: '' })}><Plus aria-hidden="true" />Add access</Button>}>
        For previews behind a login of their own: Vercel’s, a password or a service token. Each secret is sent only to its addresses.
      </CardHead>
      {data.access.length > 0 && (
        <div className="grid gap-2.5 @3xl:grid-cols-2">
          {data.access.map((a) => (
        <div key={a.id} className="flex items-center gap-3 rounded-xl border border-line px-3 py-2.5">
          <span className={cn('flex size-8 shrink-0 items-center justify-center rounded-[9px]', a.kind === 'vercel' ? 'bg-[#17181a]' : 'border border-line text-muted')}>
            {a.kind === 'vercel' ? <svg width="13" height="13" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 22 20H2z" fill="#fff" /></svg> : <KeyRound className="size-4" aria-hidden="true" />}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-[13px] font-semibold">{KIND[a.kind] || a.kind}{a.kind !== 'vercel' && a.name && <span className="ml-1.5 font-mono text-xs font-normal text-muted">{a.name}</span>}</span>
            <span className="block truncate font-mono text-xs text-muted">{a.addresses}</span>
          </span>
          <Tooltip content="Delete">
            <Button variant="subtle" size="icon-sm" className="size-7" aria-label={`Delete ${KIND[a.kind]} for ${a.addresses}`} disabled={busy} onClick={() => act(() => deleteAccess(a.id))}><Trash2 /></Button>
          </Tooltip>
        </div>
          ))}
        </div>
      )}
      {!data.access.length && !draft && <p className="m-0 text-[13px] text-muted">None yet. Most previews don’t need one.</p>}
      {draft && (
        <form onSubmit={saveDraft} className="flex flex-col gap-3.5 rounded-xl border border-line p-4">
          <div className="grid gap-3.5 @2xl:grid-cols-2">
            <Field label="Type">
              <Select value={draft.kind} onValueChange={(v) => setDraft({ ...draft, kind: v })} options={Object.entries(KIND).map(([value, label]) => ({ value, label }))} />
            </Field>
            <Field label="For addresses">
              <Input mono value={draft.addresses} onChange={set('addresses')} placeholder={draft.kind === 'vercel' ? 'my-app-*.vercel.app' : '*.preview.acme.com'} />
            </Field>
            {draft.kind !== 'vercel' && (
              <Field label={draft.kind === 'basic' ? 'Username' : 'Header name'}>
                <Input mono value={draft.name} onChange={set('name')} autoComplete="off" placeholder={draft.kind === 'basic' ? 'preview' : 'CF-Access-Client-Secret'} />
              </Field>
            )}
            <Field label={draft.kind === 'vercel' ? 'Bypass secret' : draft.kind === 'basic' ? 'Password' : 'Header value'}>
              <Input type="password" value={draft.secret} onChange={set('secret')} autoComplete="new-password" />
            </Field>
          </div>
          <p className="m-0 text-xs leading-[18px] text-muted">
            {draft.kind === 'vercel' && 'In Vercel: project Settings, Deployment Protection, Protection Bypass for Automation. Sent as the x-vercel-protection-bypass header.'}
            {draft.kind === 'basic' && 'For previews that ask for a username and password before the app loads (HTTP basic authentication).'}
            {draft.kind === 'header' && 'Any header the protection checks. For Cloudflare Access, add two: CF-Access-Client-Id and CF-Access-Client-Secret.'}
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="subtle" onClick={() => setDraft(null)}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={!valid} loading={busy}>Save access</Button>
          </div>
        </form>
      )}
    </Card>
  );
}

