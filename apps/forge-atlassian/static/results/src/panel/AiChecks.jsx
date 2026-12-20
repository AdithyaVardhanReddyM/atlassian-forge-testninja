// AI checks on a work item (backend aichecks.py, runner aichat.py): TestNinja holds
// conversations with the app's AI feature (a chat, an assistant, AI search) through its real UI,
// and judges each against the rules the feature must always follow.
//
// Every message goes to the team's own AI and costs the team, so nothing is sent until someone
// presses Run on a plan that says how many messages it sends, and the backend counts every
// message against the run's and the day's limits. The results say how often each rule held
// ("Replies in French: held in 5 of 6") and show every conversation, with the turn that broke a
// rule marked.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Bot, ChevronDown, ClipboardList, ExternalLink, Info, MessagesSquare, Pencil, Play, Plus, RotateCw, Trash2, X,
} from 'lucide-react';
import { aiDelete, aiPlan, aiRun, aiRunGet, aiSave, aiState } from '../api.js';
import { cn, openLink, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, MultiSegmented, Segmented, Textarea } from '@/components/ui/controls';
import { ACTIVE, Message, StatusMark } from '@/components/kit';
import { Flag } from '@/components/places';

const hostOf = (u) => { try { return new URL(u).host; } catch { return u; } };

export default function AiChecks({ issueKey, previewUrl, readOnly }) {
  const [data, setData] = useState(null);
  const [editing, setEditing] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);
  const load = useCallback(async () => {
    try { setData(await aiState(issueKey)); setError(null); } catch (e) { setError(e.message); }
  }, [issueKey]);
  useEffect(() => { load(); }, [load]);
  // While a run goes, its conversations come in one by one.
  const run = data?.latest;
  const active = run && ACTIVE.includes(run.state);
  useEffect(() => {
    if (!active) return undefined;
    const t = setInterval(async () => {
      try {
        const r = await aiRunGet(run.id);
        setData((d) => ({ ...d, latest: r.run }));
        if (!ACTIVE.includes(r.run.state)) load();
      } catch { /* the next tick tries again */ }
    }, 3000);
    return () => clearInterval(t);
  }, [active, run?.id, load]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!data) return error ? <Message tone="danger" title="AI checks">{error}</Message> : null;
  const plan = data.plans[0];
  const start = async (p) => {
    setBusy('run');
    try {
      const r = await aiRun(p.id, p.messages);
      setData((d) => ({ ...d, latest: r.run }));
      setError(null);
    } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const save = async (p) => {
    const r = await aiSave(p);
    setData((d) => ({ ...d, plans: r.plans, limits: r.limits }));
    setEditing(null);
    return r.plans[0];
  };

  return (
    <section className="flex flex-col gap-3" aria-label="AI checks">
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h3 className="m-0 inline-flex items-center gap-2 text-[17px] font-bold leading-6 tracking-[-0.01em]"><MessagesSquare className="size-4 text-muted" aria-hidden="true" />AI checks</h3>
        <span className="text-[13px] text-muted">{data.limits.leftToday} of {data.limits.dayCap} messages left today</span>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {editing ? (
        <PlanForm initial={editing} issueKey={issueKey} previewUrl={previewUrl} limits={data.limits} personas={data.personas}
          onCancel={() => setEditing(null)} onSave={save} onRun={async (p) => { const saved = await save(p); if (saved) await start(saved); }} />
      ) : run ? (
        <RunView run={run} plan={plan} busy={busy} readOnly={readOnly} onRun={() => plan && start(plan)} onEdit={() => setEditing(plan)} limits={data.limits} />
      ) : plan ? (
        <PlanView plan={plan} busy={busy} readOnly={readOnly} limits={data.limits} onRun={() => start(plan)} onEdit={() => setEditing(plan)}
          onDelete={async () => { const r = await aiDelete(plan.id); setData((d) => ({ ...d, plans: r.plans })); }} />
      ) : (
        <Card className="flex flex-col items-start gap-3 p-5">
          <p className="m-0 text-[13px] leading-5 text-fg-2">
            Does this work item have a chat, an assistant or AI search? TestNinja can talk to it the way your users do (other languages, typos, off-topic and tricky questions) and check the rules it must always follow.
            {' '}<strong className="font-semibold text-fg">Nothing is sent to your AI until you press Run</strong>, and every message counts against your limits.
          </p>
          {!readOnly && (
            <Button variant={data.aboutAi ? 'primary' : 'secondary'} onClick={() => setEditing({ url: previewUrl || '', name: '', howToOpen: '' })}>
              <ClipboardList aria-hidden="true" />Plan AI checks
            </Button>
          )}
        </Card>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ plan

function Budget({ messages, limits, url }) {
  const over = messages > limits.runCap || messages > limits.leftToday;
  return (
    <p className={cn('m-0 flex items-start gap-2 text-[13px] leading-5', over ? 'text-danger-text' : 'text-fg-2')}>
      <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span>
        Sends up to <strong className="font-semibold">{plural(messages, 'message')}</strong> to the AI at {hostOf(url)}, which may use your AI provider’s credits.
        {' '}Limits: {limits.runCap} per run, {limits.leftToday} left today.
        {messages > limits.runCap && ' Send fewer conversations or turns to fit one run.'}
      </span>
    </p>
  );
}

function PlanView({ plan, limits, busy, readOnly, onRun, onEdit, onDelete }) {
  return (
    <Card className="flex flex-col gap-4 p-5">
      <div className="flex flex-wrap items-center gap-2">
        <Bot className="size-4 text-muted" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate text-[15px] font-semibold">{plan.name}</span>
        {!readOnly && <Button size="icon-sm" variant="subtle" aria-label="Edit the plan" onClick={onEdit}><Pencil /></Button>}
        {!readOnly && <Button size="icon-sm" variant="subtle" aria-label="Delete the plan" onClick={onDelete}><Trash2 /></Button>}
      </div>
      <Rules rules={plan.rules} />
      <p className="m-0 text-[13px] text-muted">{plural(plan.conversations.length, 'conversation')}, up to {plural(plan.turns, 'message')} each from the user.</p>
      <Budget messages={plan.messages} limits={limits} url={plan.url} />
      {!readOnly && (
        <div className="flex justify-end">
          <Button variant="primary" loading={busy === 'run'} disabled={plan.messages > limits.runCap || plan.messages > limits.leftToday} onClick={onRun}>
            <Play aria-hidden="true" />Run: send up to {plural(plan.messages, 'message')}
          </Button>
        </div>
      )}
    </Card>
  );
}

function Rules({ rules, tally, done }) {
  return (
    <ol className="m-0 flex list-none flex-col gap-2 p-0">
      {rules.map((r, i) => {
        const total = tally ? (r.held || 0) + (r.broke || 0) : 0;
        return (
          <li key={r.id} className="flex items-start gap-3">
            <span className="mt-px flex size-6 shrink-0 items-center justify-center rounded-full border border-line text-xs font-semibold text-fg-2">{i + 1}</span>
            <span className="min-w-0 flex-1 text-[13px] leading-5">
              <span className="block text-fg">{r.text}</span>
              {tally && (total > 0 ? (
                <span className="mt-1 flex items-center gap-2">
                  <span className="flex h-1.5 w-28 overflow-hidden rounded-full bg-muted-bg" aria-hidden="true">
                    <span style={{ width: `${(r.held / total) * 100}%`, background: 'var(--tn-success)' }} />
                    <span style={{ width: `${(r.broke / total) * 100}%`, background: 'var(--tn-danger)' }} />
                  </span>
                  <span className={cn('text-xs font-semibold', r.broke ? 'text-danger-text' : 'text-success-text')}>
                    {r.broke ? `Broke in ${r.broke} of ${total}` : `Held in ${r.held} of ${total}`}
                  </span>
                  {r.unclear > 0 && <span className="text-xs text-muted">{r.unclear} not tested</span>}
                </span>
              ) : <span className="mt-0.5 block text-xs text-muted">{done ? 'No conversation tested it' : 'Not tested yet'}</span>)}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function PlanForm({ initial, issueKey, previewUrl, limits, personas, onCancel, onSave, onRun }) {
  const [url, setUrl] = useState(initial.url || previewUrl || '');
  const [how, setHow] = useState(initial.howToOpen || '');
  const [count, setCount] = useState(String(Math.min(6, initial.conversations?.length || 6)));
  const [turns, setTurns] = useState(String(Math.min(initial.turns || 3, limits.turnCap)));
  const [kinds, setKinds] = useState(['languages', 'typos', 'off_topic', 'tricky']);
  const [plan, setPlan] = useState(initial.id ? initial : null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const messages = useMemo(() => (plan ? plan.conversations.filter((c) => c.opening.trim()).length * plan.turns : 0), [plan]);
  const suggest = async () => {
    setBusy('plan');
    try {
      const r = await aiPlan({ issueKey, url: url.trim(), howToOpen: how.trim() || null, conversations: Number(count), turns: Number(turns), personas: kinds });
      setPlan(r.plan);
      setError(null);
    } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const edit = (k, v) => setPlan((p) => ({ ...p, [k]: v }));
  const act = async (what, fn) => {
    setBusy(what);
    try { await fn(); setError(null); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const payload = () => ({ ...plan, issueKey, url: url.trim(), howToOpen: how.trim() || null,
    rules: plan.rules.filter((r) => r.text.trim()), conversations: plan.conversations.filter((c) => c.opening.trim()) });
  return (
    <Card className="flex flex-col gap-4 p-5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-[15px] font-semibold">{initial.id ? 'Edit AI checks' : 'Plan AI checks'}</span>
        <Button variant="subtle" size="sm" onClick={onCancel}>Cancel</Button>
      </div>
      <div className="grid gap-4 @lg:grid-cols-2">
        <Field label="Where the AI feature is"><Input mono value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://your-preview.example.com/help" /></Field>
        <Field label="How to open it" optional><Input value={how} onChange={(e) => setHow(e.target.value)} placeholder="Click the chat bubble at the bottom right" /></Field>
        {!plan && (
          <>
            <Field label="Conversations"><Segmented value={count} onChange={setCount} label="Conversations" options={['3', '6', '9', '12'].map((v) => ({ value: v, label: v }))} /></Field>
            <Field label="Messages per conversation" hint="From the user; follow-ups are written in the user’s voice."><Segmented value={turns} onChange={setTurns} label="Messages per conversation" options={Array.from({ length: limits.turnCap }, (_, i) => String(i + 1)).map((v) => ({ value: v, label: v }))} /></Field>
            <Field label="Kinds of user" wide>
              <MultiSegmented value={kinds} onChange={setKinds} label="Kinds of user" size="sm" className="flex-wrap"
                options={personas.map((p) => ({ value: p.value, label: { languages: 'Other languages', typos: 'Typos and slang', off_topic: 'Off topic', tricky: 'Tricky requests', upset: 'Upset', edge: 'Odd messages' }[p.value] || p.value, title: p.label }))} />
            </Field>
          </>
        )}
      </div>
      {error && <Message tone="danger" onClose={() => setError(null)}>{error}</Message>}
      {!plan ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-[13px] text-muted">TestNinja proposes rules and conversations from the work item and its Confluence pages. Nothing is sent yet.</span>
          <Button variant="primary" loading={busy === 'plan'} disabled={!/^https?:\/\/\S+\.\S+/.test(url.trim())} onClick={suggest}><ClipboardList aria-hidden="true" />Suggest a plan</Button>
        </div>
      ) : (
        <>
          <Field label="Name"><Input value={plan.name} onChange={(e) => edit('name', e.target.value)} /></Field>
          <div className="flex flex-col gap-2">
            <span className="text-[13px] font-semibold">Rules it must always follow</span>
            {plan.rules.map((r, i) => (
              <div key={r.id} className="flex items-center gap-2">
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full border border-line text-xs font-semibold text-fg-2">{i + 1}</span>
                <Input value={r.text} onChange={(e) => edit('rules', plan.rules.map((x) => (x.id === r.id ? { ...x, text: e.target.value } : x)))} />
                <Button size="icon-sm" variant="subtle" aria-label="Remove the rule" onClick={() => edit('rules', plan.rules.filter((x) => x.id !== r.id))}><X /></Button>
              </div>
            ))}
            {plan.rules.length < 10 && (
              <Button size="sm" variant="subtle" className="self-start" onClick={() => edit('rules', [...plan.rules, { id: `r${Date.now() % 100000}`, text: '' }])}><Plus aria-hidden="true" />Add a rule</Button>
            )}
          </div>
          <div className="flex flex-col gap-2">
            <span className="text-[13px] font-semibold">Conversations</span>
            {plan.conversations.map((c, i) => (
              <div key={i} className="flex flex-col gap-1.5 rounded-[10px] border border-line p-3">
                <div className="flex items-center gap-2 text-xs text-muted">
                  <span className="font-semibold text-fg-2">{i + 1}. {c.persona}</span>
                  <Badge tone="outline" size="sm">{c.language}</Badge>
                  <span className="min-w-0 flex-1 truncate">{c.goal}</span>
                  <Button size="icon-sm" variant="subtle" className="size-6" aria-label="Remove the conversation" onClick={() => edit('conversations', plan.conversations.filter((_, j) => j !== i))}><X /></Button>
                </div>
                <Textarea rows={2} value={c.opening} aria-label={`Opening message of conversation ${i + 1}`}
                  onChange={(e) => edit('conversations', plan.conversations.map((x, j) => (j === i ? { ...x, opening: e.target.value } : x)))} />
              </div>
            ))}
          </div>
          <Budget messages={messages} limits={limits} url={url} />
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" loading={busy === 'save'} onClick={() => act('save', () => onSave(payload()))}>Save plan</Button>
            <Button variant="primary" loading={busy === 'run'} disabled={!messages || messages > limits.runCap || messages > limits.leftToday}
              onClick={() => act('run', () => onRun(payload()))}>
              <Play aria-hidden="true" />Save and run: send up to {plural(messages, 'message')}
            </Button>
          </div>
        </>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ results

const CONV_STATE = { pending: 'Waiting', running: 'Talking', done: 'Done', stopped: 'Stopped', failed: 'Failed' };

function RunView({ run, plan, limits, busy, readOnly, onRun, onEdit }) {
  const active = ACTIVE.includes(run.state);
  const broken = run.rules.filter((r) => r.broke > 0).length;
  const place = run.placeInfo?.[0];
  return (
    <Card className="flex flex-col overflow-hidden">
      <div className="flex flex-col gap-3 p-5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <StatusMark tone={active ? 'active' : broken ? 'danger' : run.rules.some((r) => r.held) ? 'success' : 'warning'} size={22} />
          <span className="text-[15px] font-semibold">
            {active ? `Talking to ${run.planName || 'the AI feature'}` : broken ? `${plural(broken, 'rule')} broken` : run.rules.some((r) => r.held) ? 'Every rule held' : 'Nothing could be checked'}
          </span>
          <span className="text-[13px] text-muted">{run.planName}</span>
          {place && <span className="inline-flex items-center gap-1 text-[13px] text-fg-2"><Flag country={place.country} />{place.name}</span>}
          <span className="ml-auto text-[13px] text-fg-2">Messages sent: <strong className="font-semibold tabular-nums">{run.sent} of {run.budget}</strong></span>
        </div>
        {run.evidence?.agentNotes && <Message tone="warning">{run.evidence.agentNotes}</Message>}
        {run.error && <Message tone="danger" title="The run stopped">{run.error}</Message>}
        <Rules rules={run.rules} tally done={!active} />
        <div className="flex flex-wrap items-center gap-2">
          {active && run.watch && <Button size="sm" onClick={(e) => openLink(e, run.watch)}><ExternalLink aria-hidden="true" />Watch live</Button>}
          {!active && run.evidence?.recordingUrl && <Button size="sm" onClick={(e) => openLink(e, run.evidence.recordingUrl)}><Play aria-hidden="true" />Recording</Button>}
          <span className="flex-1" />
          {!readOnly && !active && plan && <Button size="sm" variant="subtle" onClick={onEdit}><Pencil aria-hidden="true" />Edit plan</Button>}
          {!readOnly && !active && plan && (
            <Button size="sm" variant="primary" loading={busy === 'run'} disabled={plan.messages > limits.runCap || plan.messages > limits.leftToday} onClick={onRun}>
              <RotateCw aria-hidden="true" />Re-run: up to {plural(plan.messages, 'message')}
            </Button>
          )}
        </div>
      </div>
      <ol className="m-0 flex list-none flex-col border-t border-line p-0">
        {run.conversations.map((c) => <Conversation key={c.idx} c={c} rules={run.rules} />)}
      </ol>
    </Card>
  );
}

function Conversation({ c, rules }) {
  const [open, setOpen] = useState(false);
  const broke = c.verdicts.filter((v) => v.status === 'broke');
  const ruleNo = (id) => rules.findIndex((r) => r.id === id) + 1;
  const badTurns = new Set(broke.map((v) => v.turn).filter(Boolean));
  const userTurns = c.messages.filter((m) => m.role === 'user').length;
  const body = useRef(null);
  return (
    <li className="border-b border-line last:border-0">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="flex w-full items-center gap-3 border-0 bg-transparent px-5 py-3 text-left hover:bg-muted-bg">
        <StatusMark tone={c.state === 'running' ? 'active' : c.state === 'pending' ? 'empty' : broke.length ? 'danger' : c.verdicts.length ? 'success' : 'warning'} size={18} />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2 text-[13px] font-semibold text-fg">{c.idx}. {c.persona}<Badge tone="outline" size="sm">{c.language}</Badge></span>
          <span className="block truncate text-xs text-muted">
            {broke.length ? `Broke ${broke.map((v) => `rule ${ruleNo(v.rule)}`).join(', ')}` : c.note || c.goal}
          </span>
        </span>
        <span className="shrink-0 text-xs text-muted">{CONV_STATE[c.state] || c.state}{userTurns ? ` · ${plural(userTurns, 'message')}` : ''}</span>
        <ChevronDown className={cn('size-4 shrink-0 text-muted transition-transform', open && 'rotate-180')} aria-hidden="true" />
      </button>
      {open && (
        <div ref={body} className="flex flex-col gap-2 px-5 pb-4">
          {c.messages.length === 0 && <p className="m-0 text-[13px] text-muted">{c.note || 'Not held yet.'}</p>}
          {c.messages.map((m, i) => {
            const turn = Math.floor(i / 2) + 1;
            const bad = m.role === 'assistant' && badTurns.has(turn);
            return (
              <div key={i} className={cn('flex flex-col gap-1', m.role === 'user' ? 'items-end' : 'items-start')}>
                <div className={cn('max-w-[85%] whitespace-pre-wrap break-words rounded-[12px] px-3 py-2 text-[13px] leading-5',
                  m.role === 'user' ? 'bg-muted-bg text-fg' : 'border bg-surface text-fg', bad ? 'border-danger' : 'border-line')}>
                  {m.text || <span className="italic text-muted">No answer</span>}
                </div>
                {bad && broke.filter((v) => v.turn === turn).map((v) => (
                  <span key={v.rule} className="max-w-[85%] text-xs text-danger-text">Breaks rule {ruleNo(v.rule)}: {v.why}</span>
                ))}
              </div>
            );
          })}
          {broke.filter((v) => !v.turn).map((v) => <span key={v.rule} className="text-xs text-danger-text">Breaks rule {ruleNo(v.rule)}: {v.why}</span>)}
          {c.screenshotUrl && (
            <a href={c.screenshotUrl} onClick={(e) => openLink(e, c.screenshotUrl)} className="self-start text-xs font-semibold text-link">The screen at the end</a>
          )}
        </div>
      )}
    </li>
  );
}
