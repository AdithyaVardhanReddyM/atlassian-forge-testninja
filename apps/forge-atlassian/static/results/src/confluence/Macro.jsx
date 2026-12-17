// "TestNinja results" macro for Confluence pages: live results of work items, an epic, a release
// or a JQL search. Pasting a TestNinja share link or recording link into a page inserts it too,
// showing that link's work item. In its configuration view (opened when inserting or editing the macro) the
// author picks what it shows; the choice is saved with view.submit.
import React, { useEffect, useState } from 'react';
import { view } from '@forge/bridge';
import { ExternalLink } from 'lucide-react';
import { macroData } from '../api.js';
import { ago, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Field, Input, Segmented } from '@/components/ui/controls';
import { Message, NinjaMark, Skeleton } from '@/components/kit';
import { Empty, ItemStatus, ListCard, Row } from '../jira/common.jsx';

const MODES = [
  { value: 'issue', label: 'Work items', hint: 'Keys separated by commas, such as KAN-12, KAN-14', placeholder: 'KAN-12' },
  { value: 'epic', label: 'Epic', hint: 'Every work item in the epic.', placeholder: 'KAN-5' },
  { value: 'release', label: 'Release', hint: 'The fix version’s name.', placeholder: '2.4.0' },
  { value: 'jql', label: 'JQL', hint: 'Any Jira search.', placeholder: 'project = KAN AND sprint in openSprints()' },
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

function MacroConfig({ config }) {
  const [mode, setMode] = useState(config.mode || 'epic');
  const [value, setValue] = useState(config.value || '');
  const m = MODES.find((x) => x.value === mode);
  return (
    <div className="flex flex-col gap-4 bg-surface p-5 text-fg">
      <div className="flex items-center gap-2.5"><NinjaMark size={28} /><h1 className="m-0 text-[16px] font-semibold">TestNinja results</h1></div>
      <Field label="Show results for">
        <Segmented value={mode} onChange={setMode} label="Show results for" options={MODES.map(({ value: v, label }) => ({ value: v, label }))} />
      </Field>
      <Field label={m.label} hint={m.hint}>
        <Input mono={mode !== 'release'} value={value} onChange={(e) => setValue(e.target.value)} placeholder={m.placeholder} autoFocus />
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" onClick={() => view.close()}>Cancel</Button>
        <Button variant="primary" disabled={!value.trim()} onClick={() => view.submit({ config: { mode, value: value.trim() } })}>Save</Button>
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
