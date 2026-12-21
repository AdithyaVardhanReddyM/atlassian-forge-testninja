// Notifications: post to Slack, Microsoft Teams or Google Chat channels when a work item's
// testing changes state (backend notify.py). Off until an admin adds a channel's incoming
// webhook. The address is sealed once saved; only its host and last characters come back.
import React, { useEffect, useState } from 'react';
import { MessagesSquare, Pencil, Send, Trash2, Workflow } from 'lucide-react';
import { deleteChatHook, getChatHooks, saveChatHook, testChatHook } from '../api.js';
import { ago } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, MultiSegmented } from '@/components/ui/controls';
import { Message, Skeleton, StatusMark } from '@/components/kit';
import { CardHead, InlineConfirm, SectionHead } from './parts.jsx';

const EVENTS = [
  { value: 'failed', label: 'Failed', title: 'The latest run of a work item has failures' },
  { value: 'awaiting', label: 'Waiting for review', title: 'A pull request’s current commit passed and needs an approval' },
  { value: 'approved', label: 'Approved', title: 'A work item’s pull requests are approved' },
  { value: 'changes', label: 'Changes requested', title: 'Someone asked for changes' },
  { value: 'question', label: 'Needs an answer', title: 'TestNinja asked someone on a work item: criteria to confirm, an address, a sign-in' },
  { value: 'customer', label: 'Customer fixed', title: 'A customer’s reported problem is fixed, tested and merged' },
];

export default function Notifications() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(null);   // null, 'new' or a channel
  const [note, setNote] = useState(null);
  useEffect(() => { getChatHooks().then(setData).catch((e) => setError(e.message)); }, []);
  const test = async (id) => {
    setNote(null);
    try {
      const res = await testChatHook(id);
      setData(res);
      setNote(res.sent ? { tone: 'success', text: 'Sent. Look for TestNinja’s message in the channel.' } : { tone: 'danger', text: res.problem });
    } catch (e) { setError(e.message); }
  };
  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Notifications" action={!editing && data && (
        <span className="flex flex-wrap gap-2">
          <Button onClick={() => setEditing('automation')}><Workflow aria-hidden="true" />Connect an Automation rule</Button>
          <Button variant="primary" onClick={() => setEditing('new')}><MessagesSquare aria-hidden="true" />Add a channel</Button>
        </span>
      )}>
        Post to a Slack, Microsoft Teams or Google Chat channel when a work item fails testing, waits for a reviewer, is approved or gets a change request, when TestNinja needs an answer, and when a customer’s problem is fixed. Once per change, not on every run. Or start a Jira Automation rule every time a run finishes.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {note && <Message tone={note.tone} onClose={() => setNote(null)}>{note.text}</Message>}
      {editing && <HookForm hook={typeof editing === 'string' ? null : editing} automation={editing === 'automation' || editing?.kind === 'automation'}
        onDone={(res) => { if (res) setData(res); setEditing(null); }} onError={setError} />}
      {!data ? <Skeleton className="h-28 rounded-[18px]" /> : data.hooks.length === 0 && !editing ? (
        <Card className="rounded-[18px] p-5">
          <CardHead title="No channels yet">Nothing is posted anywhere until you add one. In Slack, create an incoming webhook for the channel; in Teams, add the “Post to a channel when a webhook request is received” workflow; in Google Chat, add a webhook in the space’s Apps and integrations. Paste its address here.</CardHead>
        </Card>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {data.hooks.map((h) => <HookRow key={h.id} hook={h} onEdit={() => setEditing(h)} onTest={() => test(h.id)} onChange={setData} onError={setError} />)}
        </ul>
      )}
    </div>
  );
}

function HookRow({ hook, onEdit, onTest, onChange, onError }) {
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const remove = async () => {
    setBusy(true);
    try { onChange(await deleteChatHook(hook.id)); } catch (e) { onError(e.message); } finally { setBusy(false); }
  };
  return (
    <li>
      <Card className="flex flex-col gap-3 rounded-[18px] p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="m-0 text-[15px] font-bold leading-[22px]">{hook.label}</h3>
            <p className="m-0 text-[13px] text-muted">{hook.service}, <span className="font-mono text-xs">{hook.hint}</span></p>
          </div>
          <span className="flex gap-2">
            <Button size="sm" onClick={onTest}><Send aria-hidden="true" />Send a test</Button>
            <Button size="icon-sm" variant="subtle" aria-label={`Edit ${hook.label}`} onClick={onEdit}><Pencil /></Button>
            <Button size="icon-sm" variant="subtle" aria-label={`Remove ${hook.label}`} onClick={() => setConfirm(true)}><Trash2 /></Button>
          </span>
        </div>
        <p className="m-0 text-[13px] text-fg-2">
          {hook.kind === 'automation'
            ? 'Starts the rule when a work item’s run or a test suite’s run finishes, with the result as {{webhookData}}. '
            : `Posts when: ${EVENTS.filter((e) => hook.events.includes(e.value)).map((e) => e.label.toLowerCase()).join(', ')}. `}
          {hook.projects.length ? `Only ${hook.projects.join(', ')}.` : 'Every project.'}
        </p>
        <p className="m-0 flex items-center gap-2 text-xs text-muted">
          {hook.lastError && (!hook.lastSentAt || hook.lastErrorAt > hook.lastSentAt)
            ? <><StatusMark tone="danger" size={14} />Last message failed {ago(hook.lastErrorAt)}: {hook.lastError}</>
            : hook.lastSentAt ? <><StatusMark tone="success" size={14} />Last message {ago(hook.lastSentAt)}</> : 'Nothing sent yet'}
        </p>
        {confirm && <InlineConfirm busy={busy} confirmLabel="Remove" onConfirm={remove} onCancel={() => setConfirm(false)}>TestNinja stops posting to {hook.label}.</InlineConfirm>}
      </Card>
    </li>
  );
}

// What an Automation rule gets from TestNinja, for its conditions and messages.
const FIELDS = [
  ['status', 'Passed, Failed, Not verified or Did not finish'],
  ['kind', '“work item” or “suite”'],
  ['issueKey / suite', 'what was tested'],
  ['passed, failed, notVerified, total', 'the counts'],
  ['failing', 'names of the checks that failed'],
  ['summary', 'one sentence'],
  ['address', 'where it ran'],
  ['release', 'the release it was run for'],
  ['watchUrl', 'the recording'],
];

function HookForm({ hook, automation, onDone, onError }) {
  const [label, setLabel] = useState(hook?.label || '');
  const [url, setUrl] = useState('');
  const [secret, setSecret] = useState('');
  const [events, setEvents] = useState(hook?.events || EVENTS.map((e) => e.value));
  const [projects, setProjects] = useState((hook?.projects || []).join(', '));
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      onDone(await saveChatHook({ id: hook?.id, label: label.trim(), url: url.trim() || undefined, events: automation ? ['finished'] : events,
        secret: automation ? secret.trim() || undefined : undefined, projects: projects.split(/[\s,]+/).filter(Boolean) }));
      onError(null);
    } catch (e) { onError(e.message); } finally { setBusy(false); }
  };
  if (automation) {
    return (
      <Card className="flex flex-col gap-4 rounded-[18px] p-5">
        <CardHead title={hook ? `Edit ${hook.label}` : 'Connect a Jira Automation rule'}>
          In Jira Automation, start a rule with the <strong className="font-semibold text-fg">Incoming webhook</strong> trigger and pick “Issues provided in the webhook HTTP POST body”, so a work item’s run acts on that work item. Paste the rule’s address and secret here. TestNinja starts the rule every time a run finishes, so the rule reacts at once instead of waiting a guessed time.
        </CardHead>
        <div className="grid gap-4 @2xl:grid-cols-2">
          <Field label="Name"><Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="When a release test fails" autoFocus /></Field>
          <Field label="Projects" optional hint="Project keys separated by commas. Empty: every project.">
            <Input mono value={projects} onChange={(e) => setProjects(e.target.value)} placeholder="MOVE" />
          </Field>
          <Field label="Webhook address" optional={Boolean(hook)} hint={hook ? 'Leave empty to keep the current one.' : 'Shown on the trigger, under “Webhook URL”.'}>
            <Input mono value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://api-private.atlassian.com/automation/webhooks/…" />
          </Field>
          <Field label="Secret" optional={Boolean(hook)} hint={hook ? 'Leave empty to keep the current one.' : 'Shown on the trigger, under the address.'}>
            <Input mono type="password" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder="•••••••••" />
          </Field>
        </div>
        <div className="flex flex-col gap-1.5 rounded-[12px] border border-solid border-line px-4 py-3">
          <span className="text-[13px] font-semibold text-fg">What the rule gets</span>
          <dl className="m-0 grid gap-x-4 gap-y-1 text-xs @2xl:grid-cols-2">
            {FIELDS.map(([k, v]) => (
              <div key={k} className="flex min-w-0 gap-2">
                <dt className="shrink-0 font-mono text-fg-2">{`{{webhookData.${k.split(/[ ,/]/)[0]}}}`}</dt>
                <dd className="m-0 min-w-0 truncate text-muted" title={k}>{v}</dd>
              </div>
            ))}
          </dl>
          <span className="text-xs text-muted">For example: if <span className="font-mono">{'{{webhookData.status}}'}</span> equals Failed, send a message, create a bug or move the release back.</span>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="subtle" onClick={() => onDone(null)}>Cancel</Button>
          <Button variant="primary" loading={busy} disabled={!label.trim() || (!hook && (!url.trim() || !secret.trim()))} onClick={save}>{hook ? 'Save' : 'Connect the rule'}</Button>
        </div>
      </Card>
    );
  }
  return (
    <Card className="flex flex-col gap-4 rounded-[18px] p-5">
      <CardHead title={hook ? `Edit ${hook.label}` : 'Add a channel'}>The address stays on the TestNinja service, encrypted. Anyone holding it can post to the channel, so it is never shown again.</CardHead>
      <div className="grid gap-4 @2xl:grid-cols-2">
        <Field label="Name"><Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="#qa-alerts" autoFocus /></Field>
        <Field label="Webhook address" optional={Boolean(hook)} hint={hook ? 'Leave empty to keep the current one.' : 'Slack, Microsoft Teams (Workflows) or Google Chat.'}>
          <Input mono value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://hooks.slack.com/services/…" />
        </Field>
      </div>
      <Field label="Post when">
        <MultiSegmented label="Post when" value={events} onChange={setEvents} options={EVENTS} />
      </Field>
      <Field label="Projects" optional hint="Project keys separated by commas. Empty: every project.">
        <Input mono value={projects} onChange={(e) => setProjects(e.target.value)} placeholder="KAN, WEB" />
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" onClick={() => onDone(null)}>Cancel</Button>
        <Button variant="primary" loading={busy} disabled={!label.trim() || (!hook && !url.trim())} onClick={save}>{hook ? 'Save' : 'Add channel'}</Button>
      </div>
    </Card>
  );
}
