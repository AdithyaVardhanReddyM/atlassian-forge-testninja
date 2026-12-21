// Rules: how work gets approved, which coding agent fixes failures, standing checks per project,
// and how to use TestNinja's fields, workflow rule, gadgets and automation actions across Jira.
import React, { useEffect, useState } from 'react';
import { Bot, Pin, Search, ShieldCheck, Trash2, Users, X } from 'lucide-react';
import { getRules, listStandingChecks, removeStandingCheck, saveRules, searchGroups } from '../api.js';
import { ago } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { CopyButton, Message, Skeleton } from '@/components/kit';
import { CardHead, SectionHead } from './parts.jsx';

export default function Rules() {
  const [rules, setRules] = useState(null);
  const [checks, setChecks] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    getRules().then(setRules).catch((e) => setError(e.message));
    listStandingChecks().then((r) => setChecks(r.checks)).catch((e) => setError(e.message));
  }, []);
  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Rules">Who must approve, what gets tested on every run, and which coding agent fixes failures.</SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {!rules ? <Skeleton className="h-[260px] rounded-[18px]" /> : <Approvals rules={rules} onSaved={setRules} onError={setError} />}
      {checks && <StandingChecks checks={checks} onChange={setChecks} onError={setError} />}
      <AcrossJira />
    </div>
  );
}

function Approvals({ rules, onSaved, onError }) {
  const [required, setRequired] = useState(String(rules.approvalsRequired));
  const [group, setGroup] = useState(rules.group);
  const [agent, setAgent] = useState(rules.codingAgent || '');
  const [query, setQuery] = useState('');
  const [found, setFound] = useState(null);
  const [busy, setBusy] = useState(false);
  const changed = required !== String(rules.approvalsRequired) || (group?.id || null) !== (rules.group?.id || null)
    || (agent || '') !== (rules.codingAgent || '');

  const find = async () => {
    try { setFound((await searchGroups(query)).groups); } catch (e) { onError(e.message); }
  };
  const save = async () => {
    setBusy(true);
    try {
      onSaved(await saveRules({ approvalsRequired: Number(required), group, codingAgent: agent.trim() || null }));
      onError(null);
    } catch (e) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const agentOptions = [{ value: 'none', label: 'None' }, ...rules.knownAgents,
    ...(agent && !rules.knownAgents.some((a) => a.value === agent) ? [{ value: agent, label: agent }] : [])];

  return (
    <Card className="rounded-[18px] p-5">
      <CardHead title="Approvals" action={<Button variant="primary" size="sm" disabled={!changed} loading={busy} onClick={save}>Save</Button>}>
        A pull request’s current commit must be approved in the TestNinja panel before it can merge or its work item can move to Done.
      </CardHead>
      <div className="mt-5 grid gap-6 @3xl:grid-cols-3">
        <Field label="Approvals needed per commit" hint="Different people; each person counts once.">
          <Segmented value={required} onChange={setRequired} label="Approvals needed"
            options={['1', '2', '3'].map((n) => ({ value: n, label: n }))} />
        </Field>
        <Field label="Who may approve" hint={group ? `Only members of ${group.name}.` : 'Anyone who can see the work item.'}>
          {group ? (
            <span className="inline-flex h-9 items-center gap-2 self-start rounded-[10px] border border-line pl-3 pr-1 text-sm">
              <Users className="size-4 text-muted" aria-hidden="true" />{group.name}
              <Button size="icon-sm" variant="subtle" aria-label="Allow anyone" onClick={() => setGroup(null)}><X /></Button>
            </span>
          ) : (
            <div className="flex flex-col gap-2">
              <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); find(); }}>
                <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a Jira group" />
                <Button size="icon" type="submit" aria-label="Find groups"><Search /></Button>
              </form>
              {found && (found.length ? (
                <div className="flex flex-wrap gap-1.5">
                  {found.map((g) => <Button key={g.id} size="sm" onClick={() => { setGroup(g); setFound(null); }}>{g.name}</Button>)}
                </div>
              ) : <span className="text-xs text-muted">No group matches.</span>)}
            </div>
          )}
        </Field>
        <Field label="Coding agent" hint="“Ask it to fix” on a failure posts the fix request on the pull request, mentioning this agent.">
          <Select value={agent || 'none'} onValueChange={(v) => setAgent(v === 'none' ? '' : v)} options={agentOptions} aria-label="Coding agent"
            renderValue={(o) => <><Bot className="size-4 text-muted" aria-hidden="true" />{o.label}</>} />
        </Field>
      </div>
    </Card>
  );
}

function StandingChecks({ checks, onChange, onError }) {
  const byProject = checks.reduce((m, c) => ({ ...m, [c.project]: [...(m[c.project] || []), c] }), {});
  const remove = async (id) => {
    try { onChange((await removeStandingCheck(id)).checks); } catch (e) { onError(e.message); }
  };
  return (
    <Card className="rounded-[18px] p-5">
      <CardHead title="Standing checks">
        Checked on every full run in their project, next to the work item’s own criteria. Add one from a passing result in the panel: “Keep as a standing check”.
      </CardHead>
      {checks.length === 0 ? (
        <p className="m-0 mt-4 flex items-center gap-2 text-[13px] text-muted"><Pin className="size-4" aria-hidden="true" />None yet.</p>
      ) : Object.entries(byProject).map(([project, list]) => (
        <div key={project} className="mt-4 flex flex-col gap-2">
          <span className="text-xs font-semibold text-muted">{project}</span>
          <ul className="m-0 list-none divide-y divide-line overflow-hidden rounded-[12px] border border-line p-0">
            {list.map((c) => (
              <li key={c.id} className="flex items-center gap-3 px-3.5 py-2.5 text-[13px]">
                <Pin className="size-3.5 shrink-0 text-muted" aria-hidden="true" />
                <span className="min-w-0 flex-1">{c.criterion}</span>
                <span className="shrink-0 text-xs text-muted">from {c.from}, {ago(c.createdAt)}</span>
                <Button size="icon-sm" variant="subtle" aria-label="Remove standing check" onClick={() => remove(c.id)}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </Card>
  );
}

const JQL = [
  ['Failed in the open sprint', '"TestNinja status" = Failed AND sprint in openSprints()'],
  ['Waiting for a reviewer', '"TestNinja approval" = "Awaiting approval"'],
  ['Done but never tested', 'statusCategory = Done AND ("TestNinja status" = "Not tested" OR "TestNinja status" is EMPTY)'],
  ['Builds failing (development panel)', 'development[builds].failing > 0'],
];

function AcrossJira() {
  const tips = [
    { title: 'Fields and board cards', text: 'TestNinja status, TestNinja failed and TestNinja approval are set on every tested work item. Add them to list views, filters and board card layouts.' },
    { title: 'Move to Done only when approved', text: 'In a workflow, add the validator “TestNinja: approved before Done” to the transition into Done. “TestNinja: tested and approved” also holds back work items never tested.' },
    { title: 'Dashboards', text: 'Add the gadgets “TestNinja: waiting for review”, “failing this sprint”, “pass rate by sprint” and “merged without approval”.' },
    { title: 'Automation', text: 'Rules can run a work item or a test suite (“Run TestNinja”, “Run a TestNinja test suite”, which can post its result to a release when it finishes) and read results to branch on. To act the moment a run finishes, add a rule with an Incoming webhook trigger and paste its address in Notifications.' },
    { title: 'Many at once', text: 'From a search, a sprint’s ⋯ menu or the backlog: “Test with TestNinja”. Each work item gets its own run.' },
  ];
  return (
    <Card className="rounded-[18px] p-5">
      <CardHead title="TestNinja across Jira">What admins can turn on beyond the work item panel.</CardHead>
      <ul className="m-0 mt-4 grid list-none gap-3 p-0 @3xl:grid-cols-2">
        {tips.map((t) => (
          <li key={t.title} className="flex gap-3 rounded-xl border border-line p-3.5">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden="true" />
            <span><span className="block text-[13px] font-semibold">{t.title}</span><span className="block text-[13px] leading-5 text-muted">{t.text}</span></span>
          </li>
        ))}
      </ul>
      <div className="mt-4 flex flex-col gap-2">
        <span className="text-xs font-semibold text-muted">Searches to save as filters</span>
        <ul className="m-0 list-none divide-y divide-line overflow-hidden rounded-[12px] border border-line p-0">
          {JQL.map(([label, jql]) => (
            <li key={label} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3.5 py-2.5">
              <span className="w-[220px] shrink-0 text-[13px]">{label}</span>
              <code className="min-w-0 flex-1 truncate text-xs">{jql}</code>
              <CopyButton text={jql} label="Copy" />
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}
