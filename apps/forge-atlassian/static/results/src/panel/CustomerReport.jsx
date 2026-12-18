// A customer's report in Jira Service Management (backend customers.py): the TestNinja panel on
// a service request. One loop from the customer to the fix and back:
//   1 Reproduce   the customer's words become steps and checks (editable), tried on the live
//                 app in a real browser; a failed check is the problem, with its recording
//   2 File the bug  for developers, with the steps, the recording and the checks as its
//                 acceptance criteria (so TestNinja tests the fix's pull request against them)
//   3 Fixed       when the fix is tested, approved and merged, an internal note lands on the
//                 request and the reply to the customer is drafted
//   4 Reply       the agent edits and sends it (a public comment, as the agent)
import React, { useEffect, useState } from 'react';
import { Bug, Check, Globe, Megaphone, Play, RotateCw, Send } from 'lucide-react';
import {
  customerProjects, fileCustomerBug, getRun, planCustomerReport, replyToCustomer, reproduceCustomerReport,
} from '../api.js';
import { useUserNames } from '@/lib/users';
import { ago, cn, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Textarea } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, NinjaMark, StatusMark } from '@/components/kit';

const STEPS = [
  { key: 'reproduce', label: 'Reproduce' },
  { key: 'bug', label: 'File the bug' },
  { key: 'fixed', label: 'Fixed and tested' },
  { key: 'reply', label: 'Reply to the customer' },
];
const stepOf = (state) => ({ new: 0, reproducing: 0, reproduced: 1, not_reproduced: 0, bug_filed: 2, fixed: 3, replied: 4 }[state] ?? 0);
const lines = (text) => text.split('\n').map((s) => s.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean);

export default function CustomerReport({ data, ticket, issueKey, site, me, onChanged, renderRun }) {
  const report = data.report;
  const state = report?.state || 'new';
  const [planning, setPlanning] = useState(false);
  const [editing, setEditing] = useState(!report || state === 'new');
  const [steps, setSteps] = useState((report?.steps || []).join('\n'));
  const [checks, setChecks] = useState((report?.criteria || []).join('\n'));
  const [address, setAddress] = useState(report?.address || data.defaultAddress || '');
  const [bugSummary, setBugSummary] = useState(ticket?.summary || '');
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [run, setRun] = useState(null);
  const names = useUserNames([report?.fix?.approvedBy, report?.repliedBy]);

  useEffect(() => {
    setSteps((report?.steps || []).join('\n'));
    setChecks((report?.criteria || []).join('\n'));
    if (report?.address) setAddress(report.address);
  }, [report?.id, report?.updatedAt]); // eslint-disable-line react-hooks/exhaustive-deps

  // The reproduction run, live while it goes.
  useEffect(() => {
    if (!report?.runId) { setRun(null); return undefined; }
    let live = true;
    const load = () => getRun(report.runId).then((res) => { if (live) setRun(res.run); }).catch(() => {});
    load();
    const reproducing = state === 'reproducing';
    const id = reproducing ? setInterval(() => { load(); onChanged?.(); }, 3000) : null;
    return () => { live = false; if (id) clearInterval(id); };
  }, [report?.runId, state]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (name, fn) => {
    setBusy(name);
    try { await fn(); setError(null); onChanged?.(); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const plan = () => act('plan', async () => {
    setPlanning(true);
    const res = await planCustomerReport(issueKey);
    setSteps((res.report?.steps || []).join('\n'));
    setChecks((res.report?.criteria || []).join('\n'));
    if (res.bugSummary) setBugSummary(res.bugSummary);
    setEditing(true);
  });
  const reproduce = () => act('reproduce', async () => {
    await reproduceCustomerReport({ issueKey, steps: lines(steps), criteria: lines(checks), address: address.trim() });
    setEditing(false);
  });

  const step = stepOf(state);
  const failed = (run?.results || []).filter((r) => r.status === 'failed');
  return (
    <div className="flex flex-col gap-4">
      <Card className="shadow-card">
        <div className="flex flex-col gap-4 p-5">
          <div className="flex items-start gap-3">
            <NinjaMark size={32} />
            <div className="min-w-0 flex-1">
              <h3 className="m-0 text-[17px] font-bold leading-6">Customer report</h3>
              <p className="m-0 text-[13px] text-muted">TestNinja reproduces this on the live app, files the bug for developers, and drafts your reply once the fix is tested and merged.</p>
            </div>
          </div>
          <ol className="m-0 grid list-none grid-cols-2 gap-2 p-0 @lg:grid-cols-4">
            {STEPS.map((s, i) => (
              <li key={s.key} className={cn('flex items-center gap-2 rounded-[10px] border px-3 py-2 text-[13px]', i === step ? 'border-fg font-semibold text-fg' : 'border-line text-fg-2')}>
                {i < step ? <StatusMark tone="success" size={18} /> : <span className={cn('flex size-[18px] items-center justify-center rounded-full border text-[11px] font-semibold', i === step ? 'border-fg' : 'border-line-strong text-muted')}>{i + 1}</span>}
                {s.label}
              </li>
            ))}
          </ol>

          {editing && state !== 'reproducing' && (
            <div className="flex flex-col gap-3">
              <Field label="What the customer did" hint="One step per line, in order.">
                <Textarea rows={Math.max(3, lines(steps).length + 1)} value={steps} onChange={(e) => setSteps(e.target.value)} />
              </Field>
              <Field label="What should happen" hint="Each line is checked on the app. A failed check means the problem is reproduced.">
                <Textarea rows={Math.max(2, lines(checks).length + 1)} value={checks} onChange={(e) => setChecks(e.target.value)} />
              </Field>
              <Field label="Live app" hint="Where customers use it. Remembered for the next report.">
                <Input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="https://" mono />
              </Field>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            {state === 'new' && !lines(checks).length && (
              <Button variant="primary" loading={busy === 'plan'} onClick={plan}>{busy !== 'plan' && <Play className="fill-current" aria-hidden="true" />}Plan a reproduction</Button>
            )}
            {editing && lines(checks).length > 0 && state !== 'reproducing' && (
              <Button variant="primary" loading={busy === 'reproduce'} disabled={!/^https?:\/\/\S+\.\S+/.test(address.trim())} onClick={reproduce}>
                {busy !== 'reproduce' && <Globe aria-hidden="true" />}Reproduce on the live app
              </Button>
            )}
            {editing && state === 'new' && lines(checks).length > 0 && (
              <Button variant="subtle" loading={busy === 'plan'} onClick={plan}>Plan again</Button>
            )}
            {!editing && (state === 'not_reproduced' || state === 'reproduced') && (
              <Button variant={state === 'not_reproduced' ? 'secondary' : 'subtle'} onClick={() => setEditing(true)}><RotateCw aria-hidden="true" />Change and try again</Button>
            )}
          </div>
          {planning && busy === 'plan' && <p className="m-0 text-[13px] text-muted">Reading the customer’s words…</p>}
          {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
        </div>
      </Card>

      {state === 'reproducing' && <Message tone="information" title={`Reproducing on ${report.address}`}>TestNinja follows the customer’s steps in a real browser. It takes a few minutes; you can watch below.</Message>}
      {state === 'reproduced' && failed.length > 0 && (
        <Message tone="danger" title="Reproduced">
          <span className="block"><strong className="font-semibold">Should: </strong>{failed[0].criterion}</span>
          <span className="block"><strong className="font-semibold">Does: </strong>{failed[0].observed?.replace(/\*\*|`/g, '')}</span>
        </Message>
      )}
      {state === 'not_reproduced' && (
        <Message tone="warning" title="Not reproduced">The app did what it should on {report.address}. A reply asking the customer for more detail is drafted below.</Message>
      )}

      {state === 'reproduced' && !report.bugKey && (
        <BugCard issueKey={issueKey} summary={bugSummary} setSummary={setBugSummary} onFiled={onChanged} />
      )}
      {report?.bugKey && (
        <Card>
          <div className="flex flex-wrap items-center gap-3 p-4 text-[13px]">
            <Bug className="size-4 text-danger-text" aria-hidden="true" />
            <span className="min-w-0 flex-1 text-fg-2">
              Developers have <a href={`${site}/browse/${report.bugKey}`} onClick={(e) => openLink(e, `${site}/browse/${report.bugKey}`)} className="font-semibold">{report.bugKey}</a>
              {state === 'bug_filed' ? '. When its pull request is tested, approved and merged, TestNinja notes it on this request and drafts your reply.' : '.'}
            </span>
          </div>
        </Card>
      )}
      {report?.fix && (
        <Card>
          <div className="flex flex-col gap-2 p-4 text-[13px] leading-5">
            <span className="flex items-center gap-2 font-semibold text-fg"><StatusMark tone="success" size={18} />Fixed and tested</span>
            <span className="text-fg-2">
              Pull request{' '}
              {report.fix.url ? <a href={report.fix.url} onClick={(e) => openLink(e, report.fix.url)} className="font-semibold">#{report.fix.number}</a> : `#${report.fix.number}`}
              {' '}was merged. TestNinja tested it: {report.fix.passed} of {report.fix.total} passed
              {report.fix.approvedBy ? `, approved by ${names[report.fix.approvedBy] || 'a teammate'}` : ''}.
            </span>
          </div>
        </Card>
      )}
      {(report?.replyDraft || state === 'fixed' || state === 'not_reproduced') && state !== 'replied' && (
        <ReplyCard issueKey={issueKey} draft={report?.replyDraft || ''} kind={report?.replyKind} onSent={onChanged} />
      )}
      {state === 'replied' && (
        <Card>
          <div className="flex flex-col gap-2 p-4 text-[13px] leading-5">
            <span className="flex items-center gap-2 font-semibold text-fg"><Megaphone className="size-4 text-muted" aria-hidden="true" />
              Replied to the customer {ago(report.repliedAt)}{report.repliedBy ? ` by ${report.repliedBy === me ? 'you' : (names[report.repliedBy] || 'a teammate')}` : ''}</span>
            <p className="m-0 whitespace-pre-wrap text-fg-2">{report.replyDraft}</p>
          </div>
        </Card>
      )}
      {run && renderRun?.(run)}
    </div>
  );
}

function BugCard({ issueKey, summary, setSummary, onFiled }) {
  const [projects, setProjects] = useState(null);
  const [project, setProject] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    customerProjects().then((res) => { setProjects(res.projects); setProject(res.default || res.projects[0]?.key || ''); }).catch((e) => setError(e.message));
  }, []);
  const file = async () => {
    setBusy(true);
    try { await fileCustomerBug(issueKey, project, summary.trim()); setError(null); onFiled?.(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Card className="shadow-card">
      <div className="flex flex-col gap-3 p-5">
        <span className="text-[15px] font-semibold">File the bug for developers</span>
        <p className="m-0 text-[13px] text-muted">With the customer’s steps, what should happen and what happens, the recording and a screenshot. Its acceptance criteria are the checks above, so TestNinja tests the fix’s pull request against exactly what the customer needs.</p>
        <div className="grid gap-3 @md:grid-cols-[200px_minmax(0,1fr)]">
          <Field label="Project">
            <Select value={project} onValueChange={setProject} options={(projects || []).map((p) => ({ value: p.key, label: `${p.name} (${p.key})` }))} placeholder="Pick a project" />
          </Field>
          <Field label="Bug title">
            <Input value={summary} onChange={(e) => setSummary(e.target.value)} />
          </Field>
        </div>
        <div>
          <Button variant="primary" loading={busy} disabled={!project || summary.trim().length < 3} onClick={file}>{!busy && <Bug aria-hidden="true" />}File the bug</Button>
        </div>
        {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      </div>
    </Card>
  );
}

function ReplyCard({ issueKey, draft, kind, onSent }) {
  const [text, setText] = useState(draft);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { setText(draft); }, [draft]);
  const send = async () => {
    setBusy(true);
    try { await replyToCustomer(issueKey, text.trim()); setError(null); onSent?.(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Card className="shadow-card">
      <div className="flex flex-col gap-3 p-5">
        <span className="flex items-center gap-2 text-[15px] font-semibold">Reply to the customer
          <Badge tone="outline" size="sm">{kind === 'more_info' ? 'Asks for more detail' : 'Says it’s fixed'}</Badge></span>
        <p className="m-0 text-[13px] text-muted">Drafted by TestNinja. Edit it, then send it as yourself; the customer sees it in the portal and by email.</p>
        <Textarea rows={7} value={text} onChange={(e) => setText(e.target.value)} placeholder="Write the reply…" />
        <div className="flex items-center gap-2">
          <Button variant="primary" loading={busy} disabled={text.trim().length < 3} onClick={send}>{!busy && <Send aria-hidden="true" />}Send to the customer</Button>
          <span className="flex items-center gap-1.5 text-xs text-muted"><Check className="size-3.5" aria-hidden="true" />Posted as a public reply from you</span>
        </div>
        {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      </div>
    </Card>
  );
}
