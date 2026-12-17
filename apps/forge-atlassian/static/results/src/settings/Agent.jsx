// Agent: TestNinja testing work items without anyone pressing Run, and other agents using it.
//
// - In Jira: assigning a work item to TestNinja or mentioning it in a comment starts a run, and
//   the results come back as a comment. Moving a work item into a chosen status does the same.
//   Runs started this way cover the screens chosen here.
// - Coding agents (MCP): a key per agent, shown once, and the address and setup to paste into
//   Claude Code, Cursor or VS Code. The agent can then test a work item, wait, read the failures,
//   fix and test again.
import React, { useEffect, useState } from 'react';
import { AtSign, Bot, FileCode2, KeyRound, Plus, Trash2, UserCheck, Workflow, X } from 'lucide-react';
import { createAgentKey, getAgentSettings, revokeAgentKey, saveAgentSettings } from '../api.js';
import { ago, cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Input, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { CopyButton, Message, Skeleton } from '@/components/kit';
import { CardHead, InlineConfirm, ScreenPicker, SectionHead } from './parts.jsx';
import { PlacePicker } from '@/components/places';
import { listPlaces } from '../api.js';

export default function Agent() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [newKey, setNewKey] = useState(null);

  useEffect(() => { getAgentSettings().then(setData).catch((e) => setError(e.message)); }, []);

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
    <div className="flex flex-col gap-5">
      <SectionHead title="Agent">TestNinja tests work items when it is asked in Jira, and other agents can ask it too.</SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {data === null && !error && <Skeleton className="h-[420px] rounded-[18px]" />}
      {data && (
        <>
          <InJira data={data} busy={busy} act={act} />
          <CodingAgents data={data} busy={busy} act={act} newKey={newKey} onHideKey={() => setNewKey(null)} />
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- in Jira

function InJira({ data, busy, act }) {
  const [statuses, setStatuses] = useState(data.startStatuses);
  const [screens, setScreens] = useState(data.screens);
  const [places, setPlaces] = useState(data.places || []);
  const [catalog, setCatalog] = useState([]);
  useEffect(() => { listPlaces().then((r) => setCatalog(r.places)).catch(() => {}); }, []);
  useEffect(() => { setStatuses(data.startStatuses); setScreens(data.screens); setPlaces(data.places || []); }, [data]);
  const changed = JSON.stringify(statuses) !== JSON.stringify(data.startStatuses) || JSON.stringify(screens) !== JSON.stringify(data.screens)
    || JSON.stringify(places) !== JSON.stringify(data.places || []);
  const free = data.statuses.filter((s) => !statuses.some((x) => x.id === s.id));

  const ways = [
    { Icon: UserCheck, title: 'Assign a work item to TestNinja', text: 'It tests every acceptance criterion on the pull request’s preview and comments with the results.' },
    { Icon: AtSign, title: 'Mention TestNinja in a comment', text: '“re-test criterion 3 on a phone”, “re-test the failed ones”, or an instruction such as “check the search with a very long title”. Ask “what failed?” for the latest results.' },
    { Icon: Bot, title: 'Ask in Rovo chat', text: '“What failed in this sprint?”, “Which work items are waiting for approval?”, or “Test KAN-3 on a tablet”.' },
  ];

  return (
    <Card className="rounded-[18px] p-5">
      <CardHead title="In Jira">No one has to press Run. Results come back as a comment on the work item, with the recording.</CardHead>
      <ul className="m-0 mt-4 grid list-none gap-3 p-0 @3xl:grid-cols-3">
        {ways.map((w) => (
          <li key={w.title} className="flex gap-3 rounded-xl border border-line p-3.5">
            <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted-bg text-fg-2"><w.Icon className="size-4" aria-hidden="true" /></span>
            <span className="min-w-0">
              <span className="block text-[13px] font-semibold leading-5">{w.title}</span>
              <span className="block text-[13px] leading-5 text-muted">{w.text}</span>
            </span>
          </li>
        ))}
      </ul>

      <div className="mt-5 grid gap-5 border-t border-line pt-5 @3xl:grid-cols-2">
        <div className="flex flex-col gap-2">
          <span className="flex items-center gap-2 text-[13px] font-semibold"><Workflow className="size-4 text-muted" aria-hidden="true" />Test when a work item moves to</span>
          <div className="flex flex-wrap items-center gap-2">
            {statuses.map((s) => (
              <span key={s.id} className="inline-flex h-8 items-center gap-1 rounded-lg border border-line pl-2.5 pr-1 text-[13px]">
                {s.name}
                <Button variant="subtle" size="icon-sm" className="size-6" aria-label={`Stop testing on ${s.name}`}
                  onClick={() => setStatuses(statuses.filter((x) => x.id !== s.id))}><X /></Button>
              </span>
            ))}
            {free.length > 0 && statuses.length < 10 && (
              <div className="w-[220px]">
                <Select value="" placeholder={statuses.length ? 'Add a status' : 'Choose a status'} aria-label="Add a status"
                  onValueChange={(id) => { const s = data.statuses.find((x) => x.id === id); if (s) setStatuses([...statuses, { id: s.id, name: s.name }]); }}
                  options={free.map((s) => ({ value: s.id, label: s.name }))} />
              </div>
            )}
          </div>
          <p className="m-0 text-xs leading-[18px] text-muted">
            {statuses.length ? `Moving a work item into ${statuses.map((s) => s.name).join(' or ')} starts a test.` : 'For example “Ready for testing” or “In review”. Off until you choose one.'}
          </p>
        </div>
        <div className="flex flex-col gap-2">
          <span className="text-[13px] font-semibold">Screens for these runs</span>
          <ScreenPicker value={screens} onChange={setScreens} required />
          <p className="m-0 text-xs leading-[18px] text-muted">
            {screens.length > 1 ? 'Each criterion is checked on every screen. Other browsers run at the same time as Chrome, each with its own recording.' : 'A comment can still ask for another screen or browser, as in “re-test on a phone” or “check it in Firefox”.'}
          </p>
        </div>
        <div className="flex flex-col gap-2 @3xl:col-start-2">
          <span className="text-[13px] font-semibold">Test from</span>
          <PlacePicker places={catalog} value={places} onChange={setPlaces} />
          <p className="m-0 text-xs leading-[18px] text-muted">
            {places.length ? 'These runs and pull request runs check every web screen from each place, with its language and time zone.' : 'Pull request and agent runs reach the app from the United States. A comment can ask for a place, as in “re-test from Germany”.'}
          </p>
        </div>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        {changed && <Button variant="subtle" disabled={busy} onClick={() => { setStatuses(data.startStatuses); setScreens(data.screens); setPlaces(data.places || []); }}>Undo</Button>}
        <Button variant="primary" disabled={!changed} loading={busy} onClick={() => act(() => saveAgentSettings({ startStatuses: statuses, screens, places }))}>Save</Button>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- coding agents

function setup(client, url, key) {
  const k = key || '<your key>';
  if (client === 'claude') return `claude mcp add --transport http testninja ${url} \\\n  --header "Authorization: Bearer ${k}"`;
  const json = client === 'vscode'
    ? { servers: { testninja: { type: 'http', url, headers: { Authorization: `Bearer ${k}` } } } }
    : { mcpServers: { testninja: { url, headers: { Authorization: `Bearer ${k}` } } } };
  return JSON.stringify(json, null, 2);
}

const FILE = { claude: 'terminal', cursor: '.cursor/mcp.json', vscode: '.vscode/mcp.json' };

function CodingAgents({ data, busy, act, newKey, onHideKey }) {
  const [label, setLabel] = useState('');
  const [client, setClient] = useState('claude');
  const [revoking, setRevoking] = useState(null);
  const code = setup(client, data.mcpUrl, newKey);

  return (
    <Card className="rounded-[18px] p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <CardHead title="Coding agents">
          Over MCP, a coding agent can test a work item, wait for the result, read what failed (expected, observed, screenshot, console errors) and test its fix.
        </CardHead>
      </div>

      <div className="mt-4 flex flex-col gap-2.5">
        {newKey && (
          <div className="flex flex-col gap-2 rounded-xl border border-accent p-3">
            <div className="flex gap-2">
              <Input mono readOnly value={newKey} onFocus={(e) => e.target.select()} aria-label="New key" />
              <CopyButton text={newKey} size="md" />
              <Button variant="subtle" onClick={onHideKey}>Done</Button>
            </div>
            <p className="m-0 text-xs leading-[18px] text-warning-text">Copy it now: TestNinja won’t show it again. The setup below already has it.</p>
          </div>
        )}
        {data.keys.length > 0 && (
          <ul className="m-0 flex list-none flex-col divide-y divide-line rounded-xl border border-line p-0">
            {data.keys.map((k) => (
              <li key={k.id} className="px-3.5 py-2.5">
                {revoking === k.id ? (
                  <InlineConfirm confirmLabel="Remove key" busy={busy} onCancel={() => setRevoking(null)}
                    onConfirm={() => { setRevoking(null); act(() => revokeAgentKey(k.id)); }}>
                    Agents using “{k.label}” lose access at once.
                  </InlineConfirm>
                ) : (
                  <div className="flex items-center gap-3">
                    <KeyRound className="size-4 shrink-0 text-muted" aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[13px] font-semibold">{k.label}</span>
                      <span className="block text-xs text-muted">
                        Ending <span className="font-mono text-fg-2">{k.hint}</span>, created {ago(k.createdAt)}{k.lastUsedAt ? `, last used ${ago(k.lastUsedAt)}` : ', not used yet'}
                      </span>
                    </span>
                    <Button variant="subtle" size="icon-sm" aria-label={`Remove ${k.label}`} onClick={() => setRevoking(k.id)}><Trash2 /></Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
        <form className="flex flex-wrap gap-2" onSubmit={(e) => {
          e.preventDefault();
          if (label.trim()) act(() => createAgentKey(label.trim())).then((ok) => ok && setLabel(''));
        }}>
          <Input className="min-w-[220px] flex-1" value={label} placeholder="Who uses it, e.g. “Priya’s Claude Code”" aria-label="Key name"
            onChange={(e) => setLabel(e.target.value)} />
          <Button type="submit" variant={data.keys.length ? 'secondary' : 'primary'} loading={busy} disabled={!label.trim()}>
            <Plus aria-hidden="true" />Create key
          </Button>
        </form>
      </div>

      <div className="mt-5 flex flex-col gap-2.5 border-t border-line pt-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-[13px] font-semibold">Connect your agent</span>
          <Segmented label="Coding agent" size="sm" value={client} onChange={setClient}
            options={[{ value: 'claude', label: 'Claude Code' }, { value: 'cursor', label: 'Cursor' }, { value: 'vscode', label: 'VS Code' }]} />
        </div>
        <div className="overflow-hidden rounded-xl bg-code">
          <div className="flex items-center justify-between border-b border-white/10 py-2 pl-3.5 pr-2">
            <span className="flex items-center gap-2 font-mono text-xs text-[#a3a2a1]"><FileCode2 className="size-3.5" aria-hidden="true" />{FILE[client]}</span>
            <CopyButton text={code} className="h-7 border-white/15 bg-transparent text-white hover:bg-white/10" />
          </div>
          <pre className={cn('m-0 overflow-x-auto px-4 py-3.5 font-mono [font-variant-ligatures:none] text-[12.5px] leading-5 text-[#e4e2e1]')}><code>{code}</code></pre>
        </div>
        <p className="m-0 text-xs leading-[18px] text-muted">
          Tools: <span className="font-mono">list_criteria</span>, <span className="font-mono">run_tests</span>, <span className="font-mono">get_results</span>, <span className="font-mono">get_failures</span>.
          The agent pushes its change to the work item’s pull request; TestNinja tests that commit’s preview.
        </p>
      </div>
    </Card>
  );
}
