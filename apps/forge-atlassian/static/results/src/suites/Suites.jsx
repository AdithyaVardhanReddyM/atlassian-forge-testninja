// Test suites on the TestNinja page in Jira.
//
// A suite is a set of lasting tests for a feature, a user flow or an API. The team gives
// TestNinja its documents (Confluence spec pages, work items or an epic, links, an OpenAPI
// description, notes), the address of a build or environment and a saved test account; TestNinja
// explores the app (watchable live) and proposes tests grouped by flow. People keep, edit or
// drop them. Kept tests run on any address, on a schedule, and on pull requests whose changes
// reach them (the blast radius picks them).
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft, BookOpen, Check, ChevronRight, CornerDownRight, FileCode2, FileText, Globe, Layers, Link2, ListChecks, Pencil, Play, Plus, RotateCw, Search, Smartphone, Trash2, X,
} from 'lucide-react';
import { ChromeLogo, EdgeLogo, FirefoxLogo, SafariLogo } from '@/components/brands';
import {
  deleteSuite, exploreSuite, getRun, getSuite, listAccounts, listSuites, reviewSuiteTests, runSuite, saveAccount, saveSuite, saveSuiteTest, searchSources,
} from '../api.js';
import { Run } from '../App.jsx';
import LiveRun from '../panel/LiveRun.jsx';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Segmented, Switch, Textarea } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { ACTIVE, Message, Skeleton, StatusMark, STATUS } from '@/components/kit';
import { ago, cn, openLink, plural } from '@/lib/utils';
import RichText, { shortUrl } from '../RichText.jsx';

const SOURCE_ICON = { confluence: BookOpen, jira: Layers, link: Link2, openapi: FileCode2, text: FileText };
const SOURCE_WORD = { confluence: 'Confluence page', jira: 'Work item', link: 'Link', openapi: 'API description', text: 'Notes' };

export default function Suites({ site, openId }) {
  const [view, setView] = useState(openId ? { name: 'suite', id: openId } : { name: 'list' });
  if (view.name === 'new') return <SuiteEditor onCancel={() => setView({ name: 'list' })} onSaved={(id) => setView({ name: 'suite', id })} />;
  if (view.name === 'suite') return <SuiteDetail id={view.id} site={site} onBack={() => setView({ name: 'list' })} />;
  return <SuiteList onNew={() => setView({ name: 'new' })} onOpen={(id) => setView({ name: 'suite', id })} />;
}

// ------------------------------------------------------------------ list

function SuiteList({ onNew, onOpen }) {
  const [suites, setSuites] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { listSuites().then((r) => setSuites(r.suites)).catch((e) => setError(e.message)); }, []);
  const total = (k) => (suites || []).reduce((n, s) => n + (s.counts[k] || 0), 0);
  return (
    <section className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="m-0 text-[20px] font-bold leading-7 tracking-[-0.01em]">{suites?.length ? plural(suites.length, 'suite') : 'Test suites'}</h2>
          {suites?.length > 0 && (
            <p className="m-0 text-[13px] text-muted">
              {plural(total('active'), 'test')} kept, {total('passed')} passing{total('failed') ? `, ${total('failed')} failing` : ''}{total('proposed') ? `, ${total('proposed')} proposed for review` : ''}
            </p>
          )}
        </div>
        <Button variant="primary" onClick={onNew}><Plus aria-hidden="true" />New test suite</Button>
      </div>
      {error && <Message tone="danger" title="Could not load the suites">{error}</Message>}
      {!suites ? <div className="grid gap-4 @3xl:grid-cols-2 @6xl:grid-cols-3"><Skeleton className="h-52 rounded-2xl" /><Skeleton className="h-52 rounded-2xl" /></div> : suites.length === 0 ? (
        <Card className="flex flex-col items-center gap-3 px-6 py-12 text-center">
          <span className="flex size-12 items-center justify-center rounded-2xl border border-line text-accent-text [&_svg]:size-6"><ListChecks aria-hidden="true" /></span>
          <h3 className="m-0 text-[17px] font-bold">No test suites yet</h3>
          <p className="m-0 max-w-[560px] text-[13px] leading-5 text-fg-2">
            Point TestNinja at a spec page in Confluence, an epic or a few links, and at your staging site. It reads them, uses the app the way a tester would, and proposes tests grouped by flow for you to keep.
          </p>
          <Button variant="primary" onClick={onNew}><Plus aria-hidden="true" />Create the first suite</Button>
        </Card>
      ) : (
        <div className="grid gap-4 @3xl:grid-cols-2 @6xl:grid-cols-3">
          {suites.map((s) => <SuiteCard key={s.id} s={s} onOpen={() => onOpen(s.id)} />)}
        </div>
      )}
    </section>
  );
}

// One suite: its name and address, what it is for, how its kept tests did last time, and when it
// runs.
function SuiteCard({ s, onOpen }) {
  const c = s.counts;
  const notRun = Math.max(0, c.active - c.passed - c.failed);
  const running = ACTIVE.includes(s.runState);
  const when = [
    s.onPullRequests === 'never' ? null : s.onPullRequests === 'all' ? 'on every pull request' : 'on pull requests that reach it',
    s.schedule && s.schedule !== 'none' ? (s.schedule === 'weekdays' ? 'on weekdays' : s.schedule) : null,
  ].filter(Boolean).join(' and ');
  const part = (n, color) => (n ? <i className="block h-full" style={{ width: `${(100 * n) / c.active}%`, background: color }} /> : null);
  return (
    <button type="button" onClick={onOpen}
      className="group flex min-w-0 flex-col rounded-2xl border border-line bg-surface text-left transition-colors duration-150 hover:border-line-strong">
      <div className="flex min-w-0 flex-1 flex-col gap-3 p-5">
        <div className="flex min-w-0 items-start gap-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-line text-accent-text [&_svg]:size-5">
            {s.kinds?.includes('api') && !s.kinds?.includes('web') ? <FileCode2 aria-hidden="true" /> : <ListChecks aria-hidden="true" />}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex min-w-0 items-center gap-2">
              <span className="truncate text-[15px] font-semibold leading-[22px]">{s.name}</span>
              {s.projectKey && <Badge tone="outline" size="sm">{s.projectKey}</Badge>}
            </div>
            <span className="flex min-w-0 items-center gap-1.5 text-xs text-muted">
              <Globe className="size-3.5 shrink-0" aria-hidden="true" />
              <span className="truncate">{s.targetUrl ? shortUrl(s.targetUrl, 60) : 'No address yet'}</span>
            </span>
          </div>
          {running && <Badge tone="information" size="sm"><RotateCw className="animate-spin" aria-hidden="true" />Running</Badge>}
        </div>
        {(s.goal || s.summary) && <p className="m-0 line-clamp-2 text-[13px] leading-5 text-fg-2">{s.goal || s.summary}</p>}
        <div className="mt-auto flex flex-col gap-2 pt-1">
          <span className="flex h-2 gap-px overflow-hidden rounded-full bg-muted-bg">
            {c.active > 0 && <>{part(c.passed, 'var(--tn-success)')}{part(c.failed, 'var(--tn-danger)')}{part(notRun, 'var(--tn-border-strong)')}</>}
          </span>
          <span className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
            <span className="font-semibold text-fg">{plural(c.active, 'test')} kept</span>
            {c.passed > 0 && <span className="text-success-text">{c.passed} passing</span>}
            {c.failed > 0 && <span className="font-semibold text-danger-text">{c.failed} failing</span>}
            {notRun > 0 && <span className="text-muted">{notRun} not run yet</span>}
          </span>
        </div>
      </div>
      <div className="flex min-h-[46px] items-center gap-3 border-t border-line px-5 py-2.5 text-xs text-muted">
        <span className="min-w-0 flex-1 truncate">{when ? `Runs ${when}` : 'Runs when you start it'}</span>
        {c.proposed > 0 && <Badge tone="warning" size="sm">{c.proposed} to review</Badge>}
        <ChevronRight className="size-4 shrink-0 transition-transform duration-150 group-hover:translate-x-0.5" aria-hidden="true" />
      </div>
    </button>
  );
}

// ------------------------------------------------------------------ create or edit

function SuiteEditor({ initial, onCancel, onSaved }) {
  const editing = Boolean(initial?.id);
  const [form, setForm] = useState(() => ({
    name: initial?.name || '', projectKey: initial?.projectKey || '', goal: initial?.goal || '', targetUrl: initial?.targetUrl || '',
    testAccountId: initial?.testAccountId || '', kinds: initial?.kinds || ['web'], allowChanges: initial?.allowChanges || false,
    maxTests: initial?.maxTests || 25, sources: initial?.sources || [], onPullRequests: initial?.onPullRequests || 'affected',
    schedule: initial?.schedule || 'none', steering: '',
  }));
  const [accounts, setAccounts] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v?.target ? v.target.value : v }));
  useEffect(() => {
    listAccounts().then((r) => {
      setAccounts(r.accounts || []);
      if (!initial) setForm((f) => ({ ...f, testAccountId: f.testAccountId || (r.accounts || []).find((a) => a.isDefault)?.id || '' }));
    }).catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const addSource = (src) => setForm((f) => (f.sources.some((x) => (x.id && x.id === src.id) || (x.key && x.key === src.key) || (x.url && x.url === src.url))
    ? f : { ...f, sources: [...f.sources, src] }));
  const removeSource = (i) => setForm((f) => ({ ...f, sources: f.sources.filter((_, j) => j !== i) }));
  const okUrl = /^https?:\/\/\S+\.\S+/.test(form.targetUrl.trim());
  const submit = async () => {
    setBusy(true);
    try {
      const res = await saveSuite({ ...form, suiteId: initial?.id, projectKey: form.projectKey.trim() || null,
        testAccountId: form.testAccountId || 'none', targetUrl: form.targetUrl.trim(), explore: !editing, steering: form.steering.trim() || null });
      onSaved(res.suite.id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const accountOptions = [...accounts.map((a) => ({ value: a.id, label: a.label, hint: a.username })), { value: '', label: 'Don’t sign in' }];

  return (
    <section className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <Button variant="subtle" size="sm" onClick={onCancel}><ArrowLeft aria-hidden="true" />Back</Button>
        <h2 className="m-0 text-[17px] font-bold">{editing ? `Edit ${initial.name}` : 'New test suite'}</h2>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      <Card className="flex flex-col gap-5 p-5">
        <div className="grid gap-4 @2xl:grid-cols-[2fr_1fr]">
          <Field label="Name"><Input value={form.name} onChange={set('name')} placeholder="Checkout" autoFocus /></Field>
          <Field label="Jira project" optional hint="Its pull requests can run this suite"><Input value={form.projectKey} onChange={set('projectKey')} placeholder="KAN" /></Field>
        </div>
        <Field label="What should it cover?" optional>
          <Textarea rows={2} value={form.goal} onChange={set('goal')} placeholder="For example: promo codes, totals and the order confirmation, including invalid codes" />
        </Field>
        <div className="grid gap-4 @2xl:grid-cols-2">
          <Field label="App address" hint="A build, a preview or your staging site">
            <Input mono value={form.targetUrl} onChange={set('targetUrl')} placeholder="https://staging.example.com" />
          </Field>
          <Field label="Sign in as" hint="Passwords stay encrypted in TestNinja; only the test browser types them">
            <Select value={form.testAccountId} onValueChange={set('testAccountId')} options={accountOptions} />
          </Field>
        </div>
        <NewAccount onAdded={(list, id) => { setAccounts(list); setForm((f) => ({ ...f, testAccountId: id })); }} loginUrl={form.targetUrl} />
      </Card>

      <Card className="flex flex-col gap-4 p-5">
        <div>
          <h3 className="m-0 text-[15px] font-semibold">Documents to read</h3>
          <p className="m-0 text-[13px] text-muted">Product specs, user flows, the epic and its stories, help pages, an OpenAPI description. TestNinja links each test to where it came from.</p>
        </div>
        <SourcePicker onAdd={addSource} />
        {form.sources.length > 0 && (
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
            {form.sources.map((src, i) => {
              const Icon = SOURCE_ICON[src.kind] || FileText;
              return (
                <li key={i} className="flex items-center gap-2.5 rounded-[10px] border border-line px-3 py-2 text-[13px]">
                  <Icon className="size-4 shrink-0 text-muted" aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate">{src.title || src.url || src.key}</span>
                  <span className="shrink-0 text-xs text-muted">{SOURCE_WORD[src.kind]}</span>
                  <Button variant="subtle" size="icon-sm" aria-label="Remove" onClick={() => removeSource(i)}><X /></Button>
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      <Card className="grid gap-5 p-5 @2xl:grid-cols-2">
        <Field label="Kinds of tests">
          <Segmented value={form.kinds.join('+')} onChange={(v) => set('kinds')(v.split('+'))}
            options={[{ value: 'web', label: 'In the browser' }, { value: 'api', label: 'API' }, { value: 'web+api', label: 'Both' }]} />
        </Field>
        <Field label="How many tests to propose">
          <Segmented value={String(form.maxTests)} onChange={(v) => set('maxTests')(Number(v))}
            options={[{ value: '10', label: 'About 10' }, { value: '25', label: 'About 25' }, { value: '40', label: 'About 40' }]} />
        </Field>
        <Field label="On pull requests">
          <Segmented value={form.onPullRequests} onChange={set('onPullRequests')}
            options={[{ value: 'affected', label: 'When their changes reach it' }, { value: 'all', label: 'Always' }, { value: 'never', label: 'Never' }]} />
        </Field>
        <Field label="Also run">
          <Segmented value={form.schedule} onChange={set('schedule')}
            options={[{ value: 'none', label: 'Only when asked' }, { value: 'daily', label: 'Daily' }, { value: 'weekdays', label: 'Weekdays' }, { value: 'hourly', label: 'Hourly' }]} />
        </Field>
        <label className="flex items-start gap-3 text-[13px] leading-5 @2xl:col-span-2">
          <Switch checked={form.allowChanges} onCheckedChange={set('allowChanges')} />
          <span><strong className="font-semibold">Exploring may create test data</strong><br /><span className="text-muted">Off: TestNinja only looks and reads. Nothing is deleted, paid or sent either way.</span></span>
        </label>
        {!editing && (
          <Field label="Notes for the explorer" optional className="@2xl:col-span-2">
            <Input value={form.steering} onChange={set('steering')} placeholder="For example: skip the admin area; use the product “Widget A”" />
          </Field>
        )}
      </Card>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" loading={busy} disabled={!form.name.trim() || (!editing && !okUrl)} onClick={submit}>
          {editing ? 'Save' : 'Create and explore'}
        </Button>
      </div>
    </section>
  );
}

function NewAccount({ onAdded, loginUrl }) {
  const [open, setOpen] = useState(false);
  const [a, setA] = useState({ label: '', username: '', password: '', loginUrl: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  if (!open) return <Button variant="link" size="sm" className="self-start" onClick={() => setOpen(true)}><Plus aria-hidden="true" />Add a test account</Button>;
  const save = async () => {
    setBusy(true);
    try {
      const res = await saveAccount({ label: a.label.trim() || a.username.trim(), username: a.username.trim(), password: a.password, loginUrl: a.loginUrl.trim() || (loginUrl || '').trim() || null });
      const made = (res.accounts || []).find((x) => x.username === a.username.trim());
      onAdded(res.accounts || [], made?.id || '');
      setOpen(false);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col gap-3 rounded-[12px] border border-line p-4">
      <div className="text-[13px] font-semibold">New test account</div>
      {error && <p className="m-0 text-[13px] text-danger-text">{error}</p>}
      <div className="grid gap-3 @2xl:grid-cols-2">
        <Field label="Name"><Input value={a.label} onChange={(e) => setA({ ...a, label: e.target.value })} placeholder="QA buyer" /></Field>
        <Field label="Username or email"><Input value={a.username} onChange={(e) => setA({ ...a, username: e.target.value })} autoComplete="off" /></Field>
        <Field label="Password" hint="Encrypted, never shown again, typed only by the test browser"><Input type="password" value={a.password} onChange={(e) => setA({ ...a, password: e.target.value })} autoComplete="new-password" /></Field>
        <Field label="Sign-in page" optional><Input mono value={a.loginUrl} onChange={(e) => setA({ ...a, loginUrl: e.target.value })} placeholder={loginUrl || 'https://…/login'} /></Field>
      </div>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" size="sm" onClick={() => setOpen(false)}>Cancel</Button>
        <Button size="sm" variant="primary" loading={busy} disabled={!a.username.trim() || !a.password} onClick={save}>Save account</Button>
      </div>
    </div>
  );
}

function SourcePicker({ onAdd }) {
  const [q, setQ] = useState('');
  const [found, setFound] = useState(null);
  const [link, setLink] = useState('');
  const [isApi, setIsApi] = useState(false);
  const [notes, setNotes] = useState('');
  useEffect(() => {
    if (!q.trim()) { setFound(null); return undefined; }
    const t = setTimeout(() => { searchSources(q).then(setFound).catch(() => setFound({ pages: [], issues: [] })); }, 350);
    return () => clearTimeout(t);
  }, [q]);
  const addLink = () => {
    const url = link.trim();
    if (!/^https?:\/\/\S+\.\S+/.test(url)) return;
    const page = url.match(/\/wiki\/(?:spaces\/[^/]+\/pages|pages)\/(?:edit-v2\/)?(\d+)/);
    onAdd(page ? { kind: 'confluence', id: page[1], title: decodeURIComponent(url.split('/').pop() || '').replace(/\+/g, ' ') || url }
      : { kind: isApi || /openapi|swagger/i.test(url) ? 'openapi' : 'link', url, title: url });
    setLink('');
  };
  return (
    <div className="grid gap-4 @3xl:grid-cols-2">
      <div className="flex flex-col gap-2">
        <Field label="Find a Confluence page or work item">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
            <Input className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Checkout spec, KAN-12, an epic…" />
          </div>
        </Field>
        {found && (
          <ul className="m-0 flex max-h-[220px] list-none flex-col overflow-auto rounded-[10px] border border-line p-0">
            {[...(found.pages || []).map((p) => ({ kind: 'confluence', id: p.id, title: p.title, sub: p.space })),
              ...(found.issues || []).map((i) => ({ kind: 'jira', key: i.key, title: `${i.key} ${i.summary || ''}`, sub: i.type }))].map((r) => {
              const Icon = SOURCE_ICON[r.kind];
              return (
                <li key={r.id || r.key}>
                  <button type="button" onClick={() => { onAdd({ kind: r.kind, id: r.id, key: r.key, title: r.title }); setQ(''); }}
                    className="flex w-full items-center gap-2.5 border-0 bg-transparent px-3 py-2 text-left text-[13px] hover:bg-muted-bg">
                    <Icon className="size-4 shrink-0 text-muted" aria-hidden="true" />
                    <span className="min-w-0 flex-1 truncate">{r.title}</span>
                    {r.sub && <span className="shrink-0 text-xs text-muted">{r.sub}</span>}
                  </button>
                </li>
              );
            })}
            {!found.pages?.length && !found.issues?.length && <li className="px-3 py-2 text-[13px] text-muted">Nothing found{found.pagesUnavailable ? ' (Confluence is not connected)' : ''}.</li>}
          </ul>
        )}
      </div>
      <div className="flex flex-col gap-3">
        <Field label="Or a link">
          <div className="flex gap-2">
            <Input mono value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://docs.example.com/checkout" onKeyDown={(e) => e.key === 'Enter' && addLink()} />
            <Button onClick={addLink}>Add</Button>
          </div>
        </Field>
        <label className="flex items-center gap-2 text-[13px] text-fg-2"><Switch checked={isApi} onCheckedChange={setIsApi} />It is an OpenAPI or Swagger description</label>
        <Field label="Or paste notes" optional>
          <div className="flex flex-col gap-2">
            <Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Business rules, user flows, known edge cases" />
            {notes.trim() && <Button size="sm" className="self-start" onClick={() => { onAdd({ kind: 'text', title: notes.trim().slice(0, 60), text: notes.trim() }); setNotes(''); }}>Add notes</Button>}
          </div>
        </Field>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ one suite

function SuiteDetail({ id, site, onBack }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const [openRun, setOpenRun] = useState(null);
  const [runForm, setRunForm] = useState(false);
  const [exploreNote, setExploreNote] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => getSuite(id).then(setData).catch((e) => setError(e.message)), [id]);
  useEffect(() => { load(); }, [load]);
  const exploring = data?.exploring && ACTIVE.includes(data.exploring.state);
  const running = data?.runs?.find((r) => r.purpose === 'suite' && ACTIVE.includes(r.state));
  useEffect(() => {
    if (!exploring && !running) return undefined;
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [exploring, running, load]);
  const act = async (fn) => {
    setBusy(true);
    try { await fn(); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  if (!data) return error ? <Message tone="danger" title="Could not load the suite">{error}</Message> : <Skeleton className="h-60" />;
  const s = data.suite;
  if (editing) return <SuiteEditor initial={s} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); load(); }} />;
  if (openRun) return <SuiteRun runId={openRun} onBack={() => { setOpenRun(null); load(); }} />;
  const proposed = data.tests.filter((t) => t.status === 'proposed');
  const kept = data.tests.filter((t) => t.status === 'active');
  const mismatches = (s.notes || []).filter((n) => n.kind === 'mismatch');
  const unreachable = (s.notes || []).filter((n) => n.kind === 'unreachable');
  const pageUrl = s.pageId && site ? `${site.replace(/\/$/, '')}/wiki/pages/viewpage.action?pageId=${s.pageId}` : null;

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="subtle" size="sm" onClick={onBack}><ArrowLeft aria-hidden="true" />All suites</Button>
        <h2 className="m-0 min-w-0 flex-1 truncate text-[20px] font-bold">{s.name}</h2>
        <Button size="sm" onClick={() => setEditing(true)}><Pencil aria-hidden="true" />Edit</Button>
        <Button size="sm" variant="subtle" aria-label="Delete the suite" onClick={() => act(async () => {
          if (window.confirm(`Delete the suite “${s.name}” and its ${data.tests.length} tests?`)) { await deleteSuite(id); onBack(); }
        })}><Trash2 /></Button>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      <Card className="flex flex-col gap-3 p-5">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-fg-2">
          {s.targetUrl && <a href={s.targetUrl} onClick={(e) => openLink(e, s.targetUrl)} className="inline-flex items-center gap-1.5 text-fg"><Globe className="size-3.5 text-muted" aria-hidden="true" />{shortUrl(s.targetUrl, 50)}</a>}
          <span>{plural(kept.length, 'test')} kept</span>
          {proposed.length > 0 && <span className="font-semibold text-accent-text">{proposed.length} to review</span>}
          <span>{s.onPullRequests === 'never' ? 'Not run on pull requests' : s.onPullRequests === 'all' ? 'Runs on every pull request' : 'Runs on pull requests that reach it'}</span>
          {s.schedule !== 'none' && <span>Runs {s.schedule === 'weekdays' ? 'on weekdays' : s.schedule}</span>}
          {pageUrl && <a href={pageUrl} onClick={(e) => openLink(e, pageUrl)} className="inline-flex items-center gap-1.5"><BookOpen className="size-3.5" aria-hidden="true" />Suite page in Confluence</a>}
        </div>
        {(s.summary || s.goal) && <p className="m-0 text-[13px] leading-5 text-fg-2">{s.summary || s.goal}</p>}
        {s.sources?.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {s.sources.map((src, i) => {
              const Icon = SOURCE_ICON[src.kind] || FileText;
              return <span key={i} className="inline-flex h-7 max-w-[280px] items-center gap-1.5 rounded-full border border-line px-2.5 text-xs text-fg-2"><Icon className="size-3.5 shrink-0" aria-hidden="true" /><span className="truncate">{src.title || src.url || src.key}</span></span>;
            })}
          </div>
        )}
        <div className="flex flex-wrap gap-2 border-t border-line pt-3">
          <Button variant={runForm ? 'secondary' : 'primary'} aria-expanded={runForm} disabled={!kept.length || busy || Boolean(running)} onClick={() => setRunForm(!runForm)}><Play aria-hidden="true" />{running ? 'Running' : 'Run suite'}</Button>
          <Button disabled={busy || exploring} onClick={() => setExploreNote(exploreNote == null ? '' : null)}><RotateCw aria-hidden="true" />{exploring ? 'Exploring' : 'Explore again'}</Button>
        </div>
        {runForm && <RunForm suite={s} tests={kept} busy={busy} onRun={(payload) => act(async () => { const res = await runSuite({ suiteId: id, ...payload }); setRunForm(false); setOpenRun(res.run.id); })} />}
        {exploreNote != null && (
          <div className="flex flex-wrap items-end gap-2">
            <Field label="What should it look at this time?" optional className="min-w-[260px] flex-1">
              <Input value={exploreNote} onChange={(e) => setExploreNote(e.target.value)} placeholder="For example: the new returns flow" />
            </Field>
            <Button variant="primary" loading={busy} onClick={() => act(async () => { await exploreSuite(id, exploreNote.trim() || null); setExploreNote(null); await load(); })}>Start exploring</Button>
          </div>
        )}
      </Card>

      {exploring && (
        <div className="flex flex-col gap-2">
          <h3 className="m-0 text-[15px] font-semibold">Exploring {shortUrl(s.targetUrl, 40)}</h3>
          <p className="m-0 text-[13px] text-muted">Proposed tests appear below as they are made. Nothing counts until you keep it.</p>
          <LiveRun run={{ id: data.exploring.id, results: [] }} />
        </div>
      )}
      {data.exploring?.state === 'error' && <Message tone="danger" title="Exploring stopped">{data.exploring.error}</Message>}

      {proposed.length > 0 && (
        <TestGroups title="Proposed tests" sub={`${plural(proposed.length, 'test')} waiting for review. Keep what is right, edit what is close, drop the rest.`}
          tests={proposed} all={kept} suiteId={id} onChanged={setData} review
          action={<Button size="sm" variant="primary" onClick={() => act(async () => setData(await reviewSuiteTests(id, proposed.map((t) => t.id), 'active')))}><Check aria-hidden="true" />Keep all</Button>} />
      )}
      <TestGroups title="Kept tests" sub={kept.length ? 'Run on every suite run. The mark is the latest result.' : 'None yet.'} tests={kept} all={kept} suiteId={id} onChanged={setData}
        action={<AddTest suiteId={id} all={kept} onChanged={setData} />} />

      {(mismatches.length > 0 || unreachable.length > 0) && (
        <Card className="flex flex-col gap-2 p-5">
          <h3 className="m-0 text-[15px] font-semibold">What exploring found</h3>
          {mismatches.map((m, i) => (
            <p key={`m${i}`} className="m-0 flex gap-2 text-[13px] leading-5"><StatusMark tone="warning" size={16} className="mt-0.5" />
              <span><strong className="font-semibold">{m.source || 'A document'}</strong> says {m.says} The app: {m.text}</span></p>
          ))}
          {unreachable.map((m, i) => (
            <p key={`u${i}`} className="m-0 flex gap-2 text-[13px] leading-5 text-fg-2"><StatusMark tone="neutral" size={16} className="mt-0.5" />
              <span><strong className="font-semibold">Not reached: {m.title}.</strong> {m.text}</span></p>
          ))}
        </Card>
      )}
      {s.pages?.length > 0 && (
        <details className="group rounded-[14px] border border-line bg-surface px-5 py-3">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 text-[13px] font-semibold [&::-webkit-details-marker]:hidden">
            <ChevronRight className="size-3.5 text-muted transition-transform duration-150 group-open:rotate-90" aria-hidden="true" />
            Pages of the app<span className="font-normal text-muted">{s.pages.length}</span>
          </summary>
          <ul className="m-0 mt-2 flex list-none flex-col gap-1 p-0">
            {s.pages.map((p) => <li key={p.url} className="text-[13px] text-fg-2"><span className="font-semibold text-fg">{p.title}</span> <span className="font-mono text-xs text-muted">{shortUrl(p.url, 50)}</span> {p.text}</li>)}
          </ul>
        </details>
      )}
      {data.runs.length > 0 && (
        <Card className="overflow-hidden">
          <div className="border-b border-line px-5 py-3 text-[15px] font-semibold">Runs</div>
          <ul className="m-0 list-none divide-y divide-line p-0">
            {data.runs.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => setOpenRun(r.id)} className="flex w-full items-center gap-3 border-0 bg-transparent px-5 py-2.5 text-left text-[13px] hover:bg-muted-bg">
                  <span className="w-[86px] shrink-0 font-semibold">{r.purpose === 'explore' ? 'Exploring' : r.trigger === 'pr' ? 'Pull request' : r.trigger === 'schedule' ? 'Scheduled' : 'Suite run'}</span>
                  <span className="min-w-0 flex-1 truncate text-fg-2">{ACTIVE.includes(r.state) ? 'In progress' : r.summary || r.state}</span>
                  <span className="shrink-0 text-muted">{ago(r.createdAt)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </section>
  );
}

function RunForm({ suite, tests, busy, onRun }) {
  const groups = useMemo(() => [...new Set(tests.map((t) => t.group))], [tests]);
  const [address, setAddress] = useState(suite.targetUrl || '');
  const [picked, setPicked] = useState(groups);
  const [browsers, setBrowsers] = useState(['desktop']);
  const toggle = (list, set, v) => set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return (
    <div className="flex flex-col gap-3 rounded-[12px] border border-line p-4">
      <Field label="Address"><Input mono value={address} onChange={(e) => setAddress(e.target.value)} /></Field>
      <div className="flex flex-wrap gap-x-6 gap-y-3">
        <Field label="Groups">
          <div className="flex flex-wrap gap-1.5">
            {groups.map((g) => <Chip key={g} on={picked.includes(g)} onClick={() => toggle(picked, setPicked, g)}>{g}</Chip>)}
          </div>
        </Field>
        <Field label="Browsers">
          <div className="flex flex-wrap gap-1.5">
            {RUN_BROWSERS.map(([v, l, Icon]) => (
              <Chip key={v} on={browsers.includes(v)} icon={<Icon className="size-3.5" />} onClick={() => toggle(browsers, setBrowsers, v)}>{l}</Chip>
            ))}
          </div>
        </Field>
      </div>
      <div className="flex justify-end">
        <Button variant="primary" loading={busy} disabled={!picked.length || !browsers.length}
          onClick={() => onRun({ targetUrl: address.trim() || null, groups: picked.length === groups.length ? null : picked, screens: browsers })}>
          Run {plural(tests.filter((t) => picked.includes(t.group)).length, 'test')}
        </Button>
      </div>
    </div>
  );
}

// Where a suite run tests: Chrome (desktop and phone sizes) and the other browsers.
const RUN_BROWSERS = [['desktop', 'Chrome', ChromeLogo], ['firefox', 'Firefox', FirefoxLogo], ['edge', 'Edge', EdgeLogo],
  ['safari', 'Safari on iPhone', SafariLogo], ['phone', 'Chrome, phone size', Smartphone]];

// A toggle chip: a tick when on, or its own icon (a browser's logo) whatever its state.
function Chip({ on, onClick, icon, children }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick}
      className={cn('inline-flex h-7 items-center gap-1.5 rounded-full border px-3 text-[13px] transition-colors', on ? 'border-fg bg-surface font-semibold text-fg' : 'border-line bg-transparent text-muted hover:text-fg')}>
      {icon || (on && <Check className="size-3" aria-hidden="true" />)}{children}
    </button>
  );
}

function TestGroups({ title, sub, tests, all = [], suiteId, onChanged, review, action }) {
  const groups = useMemo(() => {
    const by = new Map();
    for (const t of tests) { if (!by.has(t.group)) by.set(t.group, []); by.get(t.group).push(t); }
    return [...by.entries()];
  }, [tests]);
  return (
    <section className="flex flex-col gap-2.5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h3 className="m-0 text-[15px] font-semibold">{title}</h3><p className="m-0 text-[13px] text-muted">{sub}</p></div>
        {action}
      </div>
      {groups.map(([group, list]) => (
        <Card key={group} className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <span className="text-[13px] font-semibold">{group}</span>
            <span className="text-xs text-muted">{plural(list.length, 'test')}</span>
          </div>
          <ul className="m-0 list-none divide-y divide-line p-0">
            {list.map((t) => <TestRow key={t.id} t={t} all={all} suiteId={suiteId} onChanged={onChanged} review={review} />)}
          </ul>
        </Card>
      ))}
    </section>
  );
}

function TestRow({ t, all = [], suiteId, onChanged, review }) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const decide = async (decision) => {
    setBusy(true);
    try { onChanged(await reviewSuiteTests(suiteId, [t.id], decision)); } finally { setBusy(false); }
  };
  if (editing) return <li className="p-4"><TestForm suiteId={suiteId} test={t} all={all} onDone={(d) => { setEditing(false); if (d) onChanged(d); }} /></li>;
  const last = t.lastStatus ? STATUS[t.lastStatus] : null;
  const after = t.afterTestId ? all.find((x) => x.id === t.afterTestId) : null;
  return (
    <li className="px-4 py-3">
      <div className="flex items-start gap-3">
        {review ? <StatusMark tone="empty" size={20} className="mt-px" /> : <StatusMark tone={last?.tone || 'empty'} size={20} className="mt-px" label={last?.label || 'Not run yet'} />}
        <button type="button" onClick={() => setOpen(!open)} className="min-w-0 flex-1 border-0 bg-transparent p-0 text-left">
          <span className="block text-[14px] font-semibold leading-5 text-fg">{t.title}</span>
          <span className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-muted">
            {after && <span className="inline-flex items-center gap-1 font-semibold text-fg-2"><CornerDownRight className="size-3" aria-hidden="true" />After “{after.title}”</span>}
            {t.kind === 'api' && <span className="font-semibold text-fg-2">API</span>}
            {t.priority === 'high' && <span className="font-semibold text-fg-2">Core flow</span>}
            <span>{plural(t.steps.length, 'step')}</span>
            {t.source && <span>From {t.source}</span>}
            {t.lastRunAt && <span>Last run {ago(t.lastRunAt)}</span>}
          </span>
        </button>
        <span className="flex shrink-0 items-center gap-1.5">
          {review ? (
            <>
              <Button size="sm" variant="subtle" disabled={busy} onClick={() => decide('rejected')}>Drop</Button>
              <Button size="sm" variant="subtle" disabled={busy} onClick={() => setEditing(true)}>Edit</Button>
              <Button size="sm" variant="secondary" disabled={busy} onClick={() => decide('active')}><Check aria-hidden="true" />Keep</Button>
            </>
          ) : (
            <>
              <Button size="icon-sm" variant="subtle" aria-label="Edit the test" onClick={() => setEditing(true)}><Pencil /></Button>
              <Button size="icon-sm" variant="subtle" aria-label="Remove the test" disabled={busy} onClick={() => decide('deleted')}><Trash2 /></Button>
            </>
          )}
        </span>
      </div>
      {open && (
        <div className="mt-2 grid gap-3 pl-8 @2xl:grid-cols-2">
          <ol className="m-0 flex flex-col gap-0.5 pl-5 text-[13px] leading-5 text-fg-2">{t.steps.map((x, i) => <li key={i}><RichText text={x} className="inline [&_p]:inline" /></li>)}</ol>
          <div className="text-[13px] leading-5"><span className="text-xs font-bold text-fg-2">Passes when</span><RichText text={t.expected} className="text-fg" /></div>
        </div>
      )}
    </li>
  );
}

function AddTest({ suiteId, all = [], onChanged }) {
  const [open, setOpen] = useState(false);
  if (!open) return <Button size="sm" onClick={() => setOpen(true)}><Plus aria-hidden="true" />Add a test</Button>;
  return <div className="w-full"><TestForm suiteId={suiteId} all={all} onDone={(d) => { setOpen(false); if (d) onChanged(d); }} /></div>;
}

function TestForm({ suiteId, test, all = [], onDone }) {
  const [t, setT] = useState({ group: test?.group || '', title: test?.title || '', kind: test?.kind || 'web', steps: (test?.steps || []).join('\n'), expected: test?.expected || '', after: test?.afterTestId || 'none' });
  // A test can start where another kept test ends (sign in, then check out, then return).
  const firsts = all.filter((x) => x.id !== test?.id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const save = async () => {
    setBusy(true);
    try {
      onDone(await saveSuiteTest({ suiteId, id: test?.id, group: t.group.trim() || 'General', title: t.title.trim(), kind: t.kind,
        steps: t.steps.split('\n').map((x) => x.replace(/^\s*\d+[.)]\s*/, '').trim()).filter(Boolean), expected: t.expected.trim(), status: 'active',
        afterTestId: t.after === 'none' ? null : t.after }));
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Card className="flex flex-col gap-3 p-4">
      {error && <p className="m-0 text-[13px] text-danger-text">{error}</p>}
      <div className="grid gap-3 @2xl:grid-cols-[1fr_2fr_auto]">
        <Field label="Group"><Input value={t.group} onChange={(e) => setT({ ...t, group: e.target.value })} placeholder="Checkout" /></Field>
        <Field label="Test"><Input value={t.title} onChange={(e) => setT({ ...t, title: e.target.value })} placeholder="Promo code takes 10% off" /></Field>
        <Field label="Kind"><Segmented size="sm" value={t.kind} onChange={(v) => setT({ ...t, kind: v })} options={[{ value: 'web', label: 'Browser' }, { value: 'api', label: 'API' }]} /></Field>
      </div>
      <div className="grid gap-3 @2xl:grid-cols-2">
        <Field label="Steps, one per line"><Textarea rows={4} value={t.steps} onChange={(e) => setT({ ...t, steps: e.target.value })} placeholder={t.kind === 'api' ? 'POST https://api.example.com/v1/cart with {"code": "AUTUMN10"}' : 'Open the cart\nEnter AUTUMN10\nPress Apply'} /></Field>
        <Field label="Passes when"><Textarea rows={4} value={t.expected} onChange={(e) => setT({ ...t, expected: e.target.value })} placeholder={t.kind === 'api' ? 'Status 200 and body.total is 351' : 'The total drops by 10%'} /></Field>
      </div>
      {firsts.length > 0 && (
        <Field label="Starts after" optional hint={t.after === 'none' ? 'Starts from the app’s first page, on its own.' : 'Runs right after that test, in the same browser, from where it ended. Not tested when that test fails.'}>
          <Select value={t.after} onValueChange={(v) => setT({ ...t, after: v })} aria-label="Starts after"
            options={[{ value: 'none', label: 'Nothing: starts on its own' }, ...firsts.map((x) => ({ value: x.id, label: x.title, hint: x.group }))]} />
        </Field>
      )}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="subtle" onClick={() => onDone(null)}>Cancel</Button>
        <Button size="sm" variant="primary" loading={busy} disabled={!t.title.trim() || !t.steps.trim() || !t.expected.trim()} onClick={save}>{test ? 'Save and keep' : 'Add test'}</Button>
      </div>
    </Card>
  );
}

function SuiteRun({ runId, onBack }) {
  const [run, setRun] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(() => getRun(runId).then((r) => setRun(r.run)).catch((e) => setError(e.message)), [runId]);
  useEffect(() => { load(); }, [load]);
  const active = run && ACTIVE.includes(run.state);
  useEffect(() => {
    if (!active) return undefined;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [active, load]);
  return (
    <section className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <Button variant="subtle" size="sm" onClick={onBack}><ArrowLeft aria-hidden="true" />Back to the suite</Button>
      </div>
      {error && <Message tone="danger" title="Could not load the run">{error}</Message>}
      {!run ? <Skeleton className="h-60" /> : run.purpose === 'explore' ? (
        <Card className="flex flex-col gap-2 p-5">
          <h3 className="m-0 text-[15px] font-semibold">Exploring</h3>
          <p className="m-0 text-[13px] text-fg-2">{run.summary || run.evidence?.agentNotes || run.state}</p>
          {run.evidence?.recordingUrl && <video src={run.evidence.recordingUrl} controls className="mt-2 block w-full rounded-[10px] bg-video" />}
        </Card>
      ) : (
        <Run run={run} runNumber={1} runCount={1} ticket={{ criteria: [] }} accounts={[]} isLatest={false} busy={false}
          onRun={() => {}} onCancel={null} presets={[]} readOnly />
      )}
    </section>
  );
}
