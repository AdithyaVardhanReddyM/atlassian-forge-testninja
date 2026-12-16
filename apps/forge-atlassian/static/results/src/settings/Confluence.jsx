// Confluence: where TestNinja keeps its test report pages, the testing guide it reads before every
// run, and the address that sentences on pages are checked against.
//
// The loop: after each run TestNinja updates the report page of the work item's epic (results,
// failures, sign-off) and adds what it learned to "Testing notes". Before the next run it reads
// those notes, "Known issues", the testing guide and the spec pages linked to the work item.
import React, { useEffect, useState } from 'react';
import { BookOpen, FileText, Link2, RefreshCw, Search, X } from 'lucide-react';
import { createGuide, getConfluence, saveConfluence, searchPages, setGuide } from '../api.js';
import { ago, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Switch } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, Skeleton } from '@/components/kit';
import { CardHead, SectionHead, StepTrack } from './parts.jsx';

export default function Confluence() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = () => getConfluence().then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Confluence" action={<Button size="sm" variant="subtle" onClick={load}><RefreshCw aria-hidden="true" />Refresh</Button>}>
        TestNinja writes a test report page for each epic and reads it back, with your testing guide and linked spec pages, before the next run.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {!data ? <Skeleton className="h-[320px] rounded-[18px]" /> : !data.connected ? <NotConnected /> : (
        <>
          {data.error && <Message tone="warning" title="Confluence could not be reached">{data.error}</Message>}
          <HowItWorks data={data} />
          <Reports data={data} onSaved={setData} onError={setError} />
          <Guide data={data} onSaved={setData} onError={setError} />
          <Pages data={data} />
        </>
      )}
    </div>
  );
}

function NotConnected() {
  return (
    <Card className="flex flex-col gap-2 rounded-[18px] p-5">
      <span className="text-[15px] font-semibold">TestNinja is not installed in Confluence on this site yet</span>
      <span className="text-[13px] leading-5 text-muted">
        A site admin adds it from the app’s page (Manage apps) for Confluence. Then open any Confluence page once, come back here, and choose a space for test reports.
      </span>
    </Card>
  );
}

function HowItWorks({ data }) {
  const steps = [
    { label: 'Space chosen', state: data.spaceKey ? 'done' : 'todo' },
    { label: 'Testing guide', state: data.guide ? 'done' : 'todo' },
    { label: 'First report page', state: data.pages.length ? 'done' : 'todo' },
  ];
  return <StepTrack steps={steps} labelsBelow className="px-1" />;
}

function Reports({ data, onSaved, onError }) {
  const [s, setS] = useState({ spaceKey: data.spaceKey, reportEpics: data.reportEpics, reportReleases: data.reportReleases,
    readLinkedPages: data.readLinkedPages, checkAddress: data.checkAddress || '' });
  const [busy, setBusy] = useState(false);
  useEffect(() => { setS({ spaceKey: data.spaceKey, reportEpics: data.reportEpics, reportReleases: data.reportReleases, readLinkedPages: data.readLinkedPages, checkAddress: data.checkAddress || '' }); }, [data]);
  const changed = JSON.stringify(s) !== JSON.stringify({ spaceKey: data.spaceKey, reportEpics: data.reportEpics, reportReleases: data.reportReleases, readLinkedPages: data.readLinkedPages, checkAddress: data.checkAddress || '' });
  const save = async () => {
    setBusy(true);
    try { onSaved(await saveConfluence({ ...s, checkAddress: s.checkAddress.trim() || null })); onError(null); } catch (e) { onError(e.message); } finally { setBusy(false); }
  };
  const toggles = [
    ['reportEpics', 'A test report page for each epic', 'Work items without an epic share one page per project.'],
    ['reportReleases', 'A release report for each fix version', 'Results and sign-off for everything in the release, for audits.'],
    ['readLinkedPages', 'Read spec pages linked to the work item', 'The tester reads them for context before testing.'],
  ];
  return (
    <Card className="rounded-[18px] p-5">
      <CardHead title="Test report pages" action={<Button variant="primary" size="sm" disabled={!changed} loading={busy} onClick={save}>Save</Button>}>
        Real Confluence pages: searchable, exportable to PDF and Word, and every update is a page version. People edit “Testing notes” and “Known issues”; TestNinja rewrites only its own sections.
      </CardHead>
      <div className="mt-5 grid gap-5 @3xl:grid-cols-2">
        <Field label="Space" hint="Pages go under “TestNinja test reports” in this space.">
          <Select value={s.spaceKey || 'none'} onValueChange={(v) => setS({ ...s, spaceKey: v === 'none' ? null : v })} aria-label="Space"
            options={[{ value: 'none', label: 'No report pages' }, ...data.spaces.map((sp) => ({ value: sp.key, label: sp.name, hint: sp.key }))]} />
        </Field>
        <Field label="Check sentences against" optional hint="Used by “Check on the app” on any page. Usually your staging site.">
          <Input mono value={s.checkAddress} onChange={(e) => setS({ ...s, checkAddress: e.target.value })} placeholder="https://staging.example.com" />
        </Field>
      </div>
      <ul className="m-0 mt-5 flex list-none flex-col gap-3 border-t border-line p-0 pt-5">
        {toggles.map(([key, label, hint]) => (
          <li key={key} className="flex items-start gap-3">
            <Switch checked={Boolean(s[key])} onCheckedChange={(v) => setS({ ...s, [key]: v })} aria-label={label} className="mt-0.5" />
            <span><span className="block text-[13px] font-semibold">{label}</span><span className="block text-[13px] text-muted">{hint}</span></span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Guide({ data, onSaved, onError }) {
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState('');
  const [found, setFound] = useState(null);
  const act = async (fn) => {
    setBusy(true);
    try { onSaved(await fn()); setFound(null); onError(null); } catch (e) { onError(e.message); } finally { setBusy(false); }
  };
  return (
    <Card className="rounded-[18px] p-5">
      <CardHead title="Testing guide">
        One page the tester reads before every run: how to sign in, which data to use, what to leave alone. Anyone can edit it. Never put passwords there; they stay in Test accounts.
      </CardHead>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        {data.guide ? (
          <>
            <a href={data.guide.url} onClick={(e) => openLink(e, data.guide.url)} className="inline-flex h-9 items-center gap-2 rounded-[10px] border border-line px-3 text-sm text-fg hover:bg-muted-bg hover:no-underline">
              <BookOpen className="size-4 text-muted" aria-hidden="true" />{data.guide.title}
            </a>
            <Button size="sm" variant="subtle" onClick={() => act(() => setGuide(null))}><X aria-hidden="true" />Stop using it</Button>
          </>
        ) : (
          <>
            <Button variant="primary" size="sm" loading={busy} disabled={!data.spaceKey} onClick={() => act(createGuide)}>
              <FileText aria-hidden="true" />Create a testing guide
            </Button>
            <span className="text-[13px] text-muted">{data.spaceKey ? 'or use a page you already have:' : 'Choose a space above first, or use a page you already have:'}</span>
            <form className="flex gap-2" onSubmit={async (e) => { e.preventDefault(); try { setFound((await searchPages(query)).pages); } catch (err) { onError(err.message); } }}>
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Page title" className="w-56" />
              <Button size="icon" type="submit" aria-label="Find pages"><Search /></Button>
            </form>
          </>
        )}
      </div>
      {found && (
        <ul className="m-0 mt-3 list-none divide-y divide-line overflow-hidden rounded-[12px] border border-line p-0">
          {found.length === 0 && <li className="px-3.5 py-2.5 text-[13px] text-muted">No page matches.</li>}
          {found.map((pg) => (
            <li key={pg.id} className="flex items-center gap-3 px-3.5 py-2 text-[13px]">
              <FileText className="size-3.5 text-muted" aria-hidden="true" />
              <span className="min-w-0 flex-1 truncate">{pg.title}</span>
              <span className="text-xs text-muted">{pg.space}</span>
              <Button size="sm" onClick={() => act(() => setGuide(pg.id))}>Use this page</Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Pages({ data }) {
  if (!data.pages.length) {
    return (
      <Card className="flex items-start gap-3 rounded-[18px] p-5">
        <Link2 className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden="true" />
        <span className="text-[13px] leading-5 text-muted">Report pages appear here after the next run on a work item, once a space is chosen.</span>
      </Card>
    );
  }
  return (
    <Card className="rounded-[18px] p-5">
      <CardHead title="Pages TestNinja keeps" />
      <ul className="m-0 mt-3 list-none divide-y divide-line overflow-hidden rounded-[12px] border border-line p-0">
        {data.pages.map((pg) => (
          <li key={`${pg.kind}-${pg.ref}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3.5 py-2.5 text-[13px]">
            <FileText className="size-3.5 text-muted" aria-hidden="true" />
            <a href={pg.url || '#'} onClick={(e) => openLink(e, pg.url)} className="min-w-0 flex-1 truncate font-medium">{pg.title}</a>
            {pg.error ? <span className="text-xs text-danger-text">Last update failed: {pg.error}</span>
              : <span className="text-xs text-muted">Updated {ago(pg.updatedAt)}</span>}
          </li>
        ))}
      </ul>
    </Card>
  );
}
