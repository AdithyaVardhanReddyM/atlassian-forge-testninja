// "TestNinja results" macro for Confluence pages: live results of work items, an epic, a release
// or a JQL search. Pasting a TestNinja share link or recording link into a page inserts it too,
// showing that link's work item. In its configuration view (opened when inserting or editing the macro) the
// author picks what it shows; the choice is saved with view.submit.
import React, { useEffect, useState } from 'react';
import { view } from '@forge/bridge';
import { ExternalLink, ListChecks, Search, Ship, Zap } from 'lucide-react';
import { macroData } from '../api.js';
import { ago, cn, openLink, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Field, Input, Segmented } from '@/components/ui/controls';
import { Message, NinjaMark, Skeleton } from '@/components/kit';
import { Empty, ItemStatus, ListCard, Row } from '../jira/common.jsx';

const MODES = [
  { value: 'issue', label: 'Work items', Icon: ListChecks, what: 'A few work items you pick', field: 'Work item keys', hint: 'Keys separated by commas, such as KAN-12, KAN-14.', placeholder: 'KAN-12, KAN-14' },
  { value: 'epic', label: 'Epic', Icon: Zap, what: 'Every work item in an epic', field: 'Epic key', hint: 'New work items in the epic show up by themselves.', placeholder: 'KAN-5' },
  { value: 'release', label: 'Release', Icon: Ship, what: 'Every work item in a release', field: 'Release name', hint: 'The fix version’s name, as Jira shows it.', placeholder: 'Movelark 1.4' },
  { value: 'jql', label: 'Jira search', Icon: Search, what: 'Any JQL search', field: 'JQL', hint: 'Up to 100 work items.', placeholder: 'project = KAN AND sprint in openSprints()' },
];

export default function Macro({ context }) {
  const ext = context?.extension || {};
  const configuring = ext.macro && 'isConfiguring' in ext.macro;
  if (configuring || ext.entryPoint === 'config') return <MacroConfig config={ext.config || {}} />;
  // A TestNinja link pasted into the page becomes this macro (autoConvert): until someone edits
  // it, it shows the work item the link is about.
  const pasted = ext.autoConvertLink || ext.config?.autoConvertLink;
  const config = ext.config?.mode ? ext.config : pasted ? { mode: 'link', value: pasted } : (ext.config || {});
  return <MacroView config={config} />;
}

// Choosing what the macro shows: four kinds as cards, the field for the chosen one, and a live
// preview of what the page will show, so the author sees it match before saving.
function MacroConfig({ config }) {
  const [mode, setMode] = useState(config.mode || 'epic');
  const [value, setValue] = useState(config.value || '');
  const [preview, setPreview] = useState(null);       // null, 'loading', data or { error }
  const m = MODES.find((x) => x.value === mode);
  useEffect(() => {
    const v = value.trim();
    if (!v) { setPreview(null); return undefined; }
    setPreview('loading');
    let live = true;
    const t = setTimeout(() => {
      macroData(mode, v).then((d) => { if (live) setPreview(d); }).catch((e) => { if (live) setPreview({ error: e.message }); });
    }, 450);
    return () => { live = false; clearTimeout(t); };
  }, [mode, value]);
  const items = preview && preview !== 'loading' && !preview.error ? preview.items || [] : null;
  return (
    <div className="flex min-h-screen flex-col bg-surface text-fg">
      <div className="flex flex-col gap-5 px-6 pb-5 pt-6">
        <div className="flex items-center gap-3">
          <NinjaMark size={32} />
          <div className="min-w-0">
            <h1 className="m-0 text-[17px] font-semibold leading-6">TestNinja results</h1>
            <p className="m-0 text-[13px] text-muted">Live test results on this page, updated after every run.</p>
          </div>
        </div>
        <div className="flex flex-col gap-2">
          <span className="text-[13px] font-semibold text-fg">Show results for</span>
          <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Show results for">
            {MODES.map((x) => (
              <button key={x.value} type="button" role="radio" aria-checked={mode === x.value} onClick={() => setMode(x.value)}
                className={cn('flex items-start gap-3 rounded-[12px] border border-solid bg-surface px-3.5 py-3 text-left transition-colors duration-150',
                  mode === x.value ? 'border-fg ring-1 ring-fg' : 'border-line hover:border-line-strong')}>
                <span className={cn('flex size-8 shrink-0 items-center justify-center rounded-[8px] border border-solid', mode === x.value ? 'border-fg text-fg' : 'border-line text-fg-2')}>
                  <x.Icon className="size-4" aria-hidden="true" />
                </span>
                <span className="min-w-0">
                  <span className="block text-[13.5px] font-semibold text-fg">{x.label}</span>
                  <span className="block text-xs leading-[18px] text-muted">{x.what}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
        <Field label={m.field} hint={m.hint}>
          <Input mono={mode !== 'release'} value={value} onChange={(e) => setValue(e.target.value)} placeholder={m.placeholder} autoFocus />
        </Field>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-2 border-0 border-t border-solid border-line bg-sunken px-6 py-4">
        <span className="flex items-center justify-between gap-2 text-xs font-semibold text-muted">
          <span>Preview</span>
          {items && <span className="font-normal">{plural(items.length, 'work item')}, {items.filter((i) => i.status === 'Passed').length} passed</span>}
        </span>
        {!preview && <p className="m-0 py-6 text-center text-[13px] text-muted">Type {mode === 'jql' ? 'a search' : mode === 'release' ? 'a release name' : 'a key'} to see what the page will show.</p>}
        {preview === 'loading' && <div className="flex flex-col gap-1.5"><Skeleton className="h-9" /><Skeleton className="h-9" /><Skeleton className="h-9" /></div>}
        {preview?.error && <p className="m-0 py-4 text-center text-[13px] text-danger-text">{preview.error}</p>}
        {items && items.length === 0 && <p className="m-0 py-6 text-center text-[13px] text-muted">No work items match yet.</p>}
        {items && items.length > 0 && (
          <ListCard>
            {items.slice(0, 5).map((i) => (
              <Row key={i.key}>
                <span className="w-[76px] shrink-0 font-semibold text-link">{i.key}</span>
                <span className="min-w-0 flex-1 truncate text-fg-2">{i.title || i.summary || ''}</span>
                <ItemStatus status={i.status} />
              </Row>
            ))}
            {items.length > 5 && <Row><span className="text-xs text-muted">and {items.length - 5} more</span></Row>}
          </ListCard>
        )}
      </div>
      <div className="flex shrink-0 justify-end gap-2 border-0 border-t border-solid border-line px-6 py-3.5">
        <Button variant="subtle" onClick={() => view.close()}>Cancel</Button>
        <Button variant="primary" disabled={!value.trim()} onClick={() => view.submit({ config: { mode, value: value.trim() } })}>{config.mode ? 'Save' : 'Insert'}</Button>
      </div>
    </div>
  );
}

function MacroView({ config }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    macroData(config.mode || 'issue', config.value || '').then(setData).catch((e) => setError(e.message));
  }, [config.mode, config.value]);
  if (error) return <Message tone="danger" title="TestNinja could not load these results">{error}</Message>;
  if (!data) return <div className="flex flex-col gap-2 p-1"><Skeleton className="h-9" /><Skeleton className="h-9" /></div>;
  if (!data.configured) return <Empty>Edit this macro to choose which work items it shows.</Empty>;
  if (data.linkProblem) return <Empty>{data.linkProblem}</Empty>;
  const site = (data.site || '').replace(/\/$/, '');
  const passed = data.items.filter((i) => i.status === 'Passed').length;
  const tested = data.items.filter((i) => i.status !== 'Not tested').length;
  return (
    <div className="flex flex-col gap-2 bg-transparent text-fg">
      <div className="flex flex-wrap items-baseline gap-x-3 text-[13px] text-fg-2">
        <span className="inline-flex items-center gap-1.5 font-semibold text-fg"><NinjaMark size={18} />TestNinja</span>
        <span>{passed} of {data.items.length} passed, {tested} tested</span>
      </div>
      <ListCard>
        {data.items.length === 0 && <Empty>No work items match.</Empty>}
        {data.items.map((i) => {
          const url = `${site}/browse/${i.key}`;
          return (
            <Row key={i.key}>
              <a href={url} onClick={(e) => openLink(e, url)} className="w-[76px] shrink-0 font-semibold">{i.key}</a>
              <span className="min-w-0 flex-1 truncate text-fg-2">{i.title || i.summary || ''}</span>
              {i.statusLine && <span className="hidden shrink-0 text-xs text-muted @md:inline">{i.statusLine}{i.testedAt ? `, ${ago(i.testedAt)}` : ''}</span>}
              <ItemStatus status={i.status} />
            </Row>
          );
        })}
      </ListCard>
      {data.run && data.run.results?.some((r) => r.status === 'failed') && (
        <ListCard>
          {data.run.results.filter((r) => r.status === 'failed').map((r) => (
            <Row key={r.position} className="items-start">
              <ItemStatus status="Failed" />
              <span className="min-w-0 flex-1">{r.criterion}</span>
              {r.screenshotUrl && (
                <a href={r.screenshotUrl} onClick={(e) => openLink(e, r.screenshotUrl)} className="inline-flex shrink-0 items-center gap-1 text-xs">Screenshot<ExternalLink className="size-3" aria-hidden="true" /></a>
              )}
            </Row>
          ))}
        </ListCard>
      )}
    </div>
  );
}
