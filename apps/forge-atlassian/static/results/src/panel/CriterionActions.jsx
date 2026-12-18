// What a person can do with one criterion's result, at the foot of its card in the panel.
//
// Any result: copy a link that opens the recording at this criterion.
// A failure (or an unverified check): create a bug (prefilled, with similar open bugs shown
// first), copy a prompt for a coding agent, post it on the pull request for the team's coding
// agent, accept it as a known issue. Any result: comment, say the result is wrong. A pass: keep it
// as a standing check, tested on every run in the project.
//
// Forms open in place under the card (no modals: Jira's tall iframe can put them out of view).
import React, { useState } from 'react';
import {
  Bot, Bug, Check, ClipboardCopy, Flag, Hand, Link2, MessageSquare, MonitorPlay, MoreHorizontal, Pin, ShieldCheck, X,
  ChevronRight,
} from 'lucide-react';
import {
  acceptKnownIssue, addCriterionNote, addStandingCheck, bugDraft, createBug, fixPrompt, handOff, releasePersonCheck,
} from '../api.js';
import { HandForm } from './PersonCheck.jsx';
import RichText from '../RichText.jsx';
import { ago, cn, openLink } from '@/lib/utils';
import { useUserNames } from '@/lib/users';
import { Button } from '@/components/ui/button';
import { Field, Input, Textarea } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from '@/components/ui/overlays';
import { copyText, Message } from '@/components/kit';

const NOTE_LABEL = { comment: 'Comment', wrong: 'Says the result is wrong', known_issue: 'Accepted as a known issue', checked: 'Checked by hand' };

export function CriterionNotes({ r, me }) {
  // A check by hand shows its own answer (PersonCheck), so its note is not repeated here.
  const notes = (r.notes || []).filter((n) => !(n.kind === 'checked' && r.checkedBy));
  const names = useUserNames(notes.map((n) => n.accountId));
  if (!notes.length) return null;
  return (
    <ul className="m-0 flex list-none flex-col gap-2 p-0">
      {notes.map((n, i) => (
        <li key={i} className="flex gap-2.5 rounded-[10px] border border-line px-3.5 py-2.5 text-[13px] leading-5">
          {n.kind === 'wrong' ? <Flag className="mt-0.5 size-3.5 shrink-0 text-warning-text" aria-hidden="true" />
            : n.kind === 'known_issue' ? <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-discovery-text" aria-hidden="true" />
              : n.kind === 'checked' ? <Hand className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden="true" />
              : <MessageSquare className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden="true" />}
          <span className="min-w-0 flex-1">
            <span className="block text-xs text-muted">
              <strong className="font-semibold text-fg-2">{n.accountId === me ? 'You' : (names[n.accountId] || 'A teammate')}</strong>
              {' '}{NOTE_LABEL[n.kind] === 'Comment' ? '' : `${NOTE_LABEL[n.kind].toLowerCase()}, `}{ago(n.at)}
            </span>
            <RichText text={n.body} className="text-fg" />
          </span>
        </li>
      ))}
    </ul>
  );
}

export default function CriterionActions({ r, run, isLatest, codingAgent, site, onChanged }) {
  const [mode, setMode] = useState(null);   // comment | wrong | accept | bug | prompt
  const [done, setDone] = useState(null);   // a short confirmation
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const problem = r.status === 'failed' || r.status === 'could_not_verify';
  const passed = r.status === 'passed' || r.status === 'overridden';
  const hasPr = Boolean(run.pullRequest || run.prOpen);

  const act = async (fn, message) => {
    setBusy(true);
    try {
      await fn();
      setError(null);
      setMode(null);
      setDone(message);
      onChanged?.();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const copyPrompt = async () => {
    setBusy(true);
    try {
      const res = await fixPrompt(run.id, r.position);
      await copyText(res.prompt);
      setDone('Fix prompt copied. Paste it into your coding agent.');
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex flex-wrap items-center gap-2">
        {problem && r.status === 'failed' && (
          <Button size="sm" onClick={() => { setMode(mode === 'bug' ? null : 'bug'); setDone(null); }}
            aria-expanded={mode === 'bug'}><Bug aria-hidden="true" />Create bug</Button>
        )}
        {problem && !r.byPerson && <Button size="sm" loading={busy && !mode} onClick={copyPrompt}><ClipboardCopy aria-hidden="true" />Copy fix prompt</Button>}
        {(r.bugs || []).map((key) => (
          <a key={key} href={`${site}/browse/${key}`} onClick={(e) => openLink(e, `${site}/browse/${key}`)}
            className="inline-flex h-8 items-center gap-1.5 rounded-[10px] border border-line px-2.5 text-[13px] text-fg hover:bg-muted-bg hover:no-underline">
            <Bug className="size-3.5 text-danger-text" aria-hidden="true" />{key}
          </a>
        ))}
        <Menu>
          <MenuTrigger asChild>
            <Button size="icon-sm" variant="subtle" aria-label={`More for criterion ${r.position}`}><MoreHorizontal /></Button>
          </MenuTrigger>
          <MenuContent align="start">
            {problem && codingAgent && hasPr && (
              <MenuItem icon={<Bot />} onSelect={() => act(() => handOff(run.id, r.position), `Posted on the pull request for ${codingAgent}.`)}>
                Ask {codingAgent} to fix it
              </MenuItem>
            )}
            {problem && isLatest && !r.byPerson && <MenuItem icon={<ShieldCheck />} onSelect={() => setMode('accept')}>Accept as a known issue</MenuItem>}
            {(problem || r.status === 'not_tested') && isLatest && !r.byPerson && (
              <MenuItem icon={<Hand />} onSelect={() => { setMode('hand'); setDone(null); }}>Hand to a person to check</MenuItem>
            )}
            {r.byPerson && (
              <MenuItem icon={<MonitorPlay />} onSelect={() => act(() => releasePersonCheck(run.issueKey, r.criterion),
                'From the next run on, the browser checks this again.')}>Give back to the browser</MenuItem>
            )}
            {passed && !r.standing && (
              <MenuItem icon={<Pin />} onSelect={() => act(async () => {
                const res = await addStandingCheck(run.id, r.position);
                setDone(res.already ? `Already a standing check in ${res.project}.` : `Every run in ${res.project} now checks this too.`);
              }, null)}>Keep as a standing check</MenuItem>
            )}
            {(problem || passed) && <MenuSeparator />}
            {run.watchUrl && (
              <MenuItem icon={<Link2 />} onSelect={() => act(async () => {
                await copyText(`${run.watchUrl}&c=${r.position}`);
              }, 'Link copied. It opens the recording at this criterion, for anyone who has it.')}>Copy link to this moment</MenuItem>
            )}
            <MenuItem icon={<MessageSquare />} onSelect={() => setMode('comment')}>Comment</MenuItem>
            <MenuItem icon={<Flag />} onSelect={() => setMode('wrong')}>This result is wrong</MenuItem>
          </MenuContent>
        </Menu>
      </div>

      {done && (
        <p className="m-0 flex items-center gap-2 text-[13px] text-success-text">
          <Check className="size-3.5" aria-hidden="true" />{done}
          <button type="button" onClick={() => setDone(null)} aria-label="Dismiss" className="ml-1 border-0 bg-transparent p-0 text-muted hover:text-fg"><X className="size-3.5" /></button>
        </p>
      )}
      {error && !mode && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      {(mode === 'comment' || mode === 'wrong' || mode === 'accept') && (
        <NoteForm mode={mode} busy={busy} error={error} onCancel={() => { setMode(null); setError(null); }}
          onSubmit={(text) => (mode === 'accept'
            ? act(() => acceptKnownIssue(run.id, r.position, text), 'Accepted. It no longer blocks approval or Done.')
            : act(() => addCriterionNote(run.id, r.position, mode, text),
              mode === 'wrong' ? 'Thanks. Marked as a wrong result, so the tester’s accuracy can be checked.' : 'Comment added.'))} />
      )}
      {mode === 'hand' && (
        <HandForm issueKey={run.issueKey} runId={run.id} position={r.position} onCancel={() => setMode(null)}
          onDone={(name) => { setMode(null); setDone(name ? `Handed to ${name}. TestNinja mentioned them on the work item.` : 'Waiting for anyone on the team to check it by hand.'); onChanged?.(); }} />
      )}
      {mode === 'bug' && (
        <BugForm run={run} r={r} site={site} onCancel={() => setMode(null)}
          onCreated={(key) => { setMode(null); setDone(`Created ${key}. TestNinja comments there when a re-test passes.`); onChanged?.(); }} />
      )}
    </div>
  );
}

function NoteForm({ mode, busy, error, onCancel, onSubmit }) {
  const [text, setText] = useState('');
  const copy = {
    comment: { label: 'Comment', placeholder: 'For example: this is expected until the copy is final', action: 'Add comment' },
    wrong: { label: 'What did the tester get wrong?', placeholder: 'For example: the counter did change; it updates after a short delay', action: 'Report wrong result' },
    accept: { label: 'Why is this acceptable for now?', placeholder: 'For example: known issue KAN-40, fixed in the next release', action: 'Accept as known issue' },
  }[mode];
  return (
    <div className="flex flex-col gap-3 rounded-[12px] border border-line p-3.5">
      <Field label={copy.label} error={error}
        hint={mode === 'accept' ? 'The result then counts as accepted for approval and for moving to Done.' : undefined}>
        <Textarea rows={2} autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={copy.placeholder} />
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" size="sm" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" size="sm" loading={busy} disabled={text.trim().length < 3} onClick={() => onSubmit(text.trim())}>{copy.action}</Button>
      </div>
    </div>
  );
}

function BugForm({ run, r, site, onCancel, onCreated }) {
  const [draft, setDraft] = useState(null);
  const [summary, setSummary] = useState('');
  const [type, setType] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  React.useEffect(() => {
    bugDraft(run.id, r.position).then((d) => {
      setDraft(d);
      setSummary(d.summary);
      setType(d.issueTypes[0]?.id || '');
    }).catch((e) => setError(e.message));
  }, [run.id, r.position]);

  const create = async () => {
    setBusy(true);
    try {
      const res = await createBug(run.id, r.position, summary.trim(), type);
      onCreated(res.key);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (!draft) {
    return (
      <div className="rounded-[12px] border border-line p-3.5 text-[13px] text-muted">
        {error ? <Message tone="danger" title="Could not prepare the bug" onClose={onCancel}>{error}</Message> : 'Preparing the bug and looking for similar ones…'}
      </div>
    );
  }
  const others = [...draft.existing.map((e) => ({ key: e.key, summary: 'Created from this check earlier', status: null })), ...draft.similar];
  return (
    <div className="flex flex-col gap-3 rounded-[12px] border border-line p-3.5">
      {others.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-fg-2">Similar open work items. Check these before adding another.</span>
          <ul className="m-0 flex list-none flex-col gap-1 p-0">
            {others.map((o) => (
              <li key={o.key} className="flex items-center gap-2 text-[13px]">
                <a href={`${site}/browse/${o.key}`} onClick={(e) => openLink(e, `${site}/browse/${o.key}`)} className="font-semibold">{o.key}</a>
                <span className="min-w-0 truncate text-fg-2">{o.summary}</span>
                {o.status && <span className="shrink-0 text-xs text-muted">{o.status}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="grid gap-3 @lg:grid-cols-[1fr_160px]">
        <Field label="Summary"><Input value={summary} onChange={(e) => setSummary(e.target.value)} /></Field>
        <Field label="Type">
          <Select value={type} onValueChange={setType} options={draft.issueTypes.map((t) => ({ value: t.id, label: t.name }))} />
        </Field>
      </div>
      <details className="group text-[13px] text-fg-2">
        <summary className="flex cursor-pointer list-none items-center gap-1.5 font-medium text-fg [&::-webkit-details-marker]:hidden">
          <ChevronRight className="size-3.5 text-muted transition-transform duration-150 group-open:rotate-90" aria-hidden="true" />What the bug will say
        </summary>
        <div className="mt-2 flex flex-col gap-1.5">
          {draft.steps.length > 0 && <ol className="m-0 pl-5">{draft.steps.map((s, i) => <li key={i}><RichText text={s} className="inline [&_p]:inline" /></li>)}</ol>}
          {draft.expected && <div><strong>Expected:</strong> <RichText text={draft.expected} className="inline [&_p]:inline" /></div>}
          {draft.observed && <div><strong>What happened:</strong> <RichText text={draft.observed} className="inline [&_p]:inline" /></div>}
          <div className="text-muted">With the screenshot, the console errors and a link back to {run.issueKey}. Linked to {run.issueKey} as related.</div>
        </div>
      </details>
      {error && <Message tone="danger" title="Could not create the bug" onClose={() => setError(null)}>{error}</Message>}
      <div className={cn('flex justify-end gap-2')}>
        <Button variant="subtle" size="sm" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" size="sm" loading={busy} disabled={!summary.trim() || !type} onClick={create}>
          <Bug aria-hidden="true" />Create in {draft.project}
        </Button>
      </div>
    </div>
  );
}
