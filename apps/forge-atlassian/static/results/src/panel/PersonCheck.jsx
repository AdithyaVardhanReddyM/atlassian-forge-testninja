// Checks for a person (backend personchecks.py): a check a browser cannot do, marked "[by hand]"
// on the work item or handed to someone from the criterion's menu.
//   PersonCheck  inside the criterion: who it waits for, and "It works" / "Found a problem"
//                with a note; once done, who checked it and what they said
//   HandForm     pick the person (people who can work on the work item), or anyone
import React, { useEffect, useState } from 'react';
import { Check, Hand, Search, UserRound, X } from 'lucide-react';
import { checkedByHand, handToPerson, searchUsers } from '../api.js';
import { useUserNames } from '@/lib/users';
import { ago, cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Field, Input, Textarea } from '@/components/ui/controls';
import { Avatar, Message } from '@/components/kit';

export function PersonCheck({ r, runId, assignee, me, isLatest, onChanged }) {
  const [mode, setMode] = useState(null);           // problem
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const names = useUserNames([assignee, r.checkedBy]);
  const waiting = r.status === 'could_not_verify';
  const mine = assignee && assignee === me;

  const answer = async (outcome) => {
    setBusy(true);
    try {
      await checkedByHand(runId, r.position, outcome, note.trim() || null);
      setError(null); setMode(null); onChanged?.();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  if (!waiting && r.checkedBy) {
    const who = r.checkedBy === me ? 'you' : (names[r.checkedBy] || 'a teammate');
    return (
      <div className={cn('flex gap-2.5 rounded-[10px] border px-3.5 py-3 text-[13px] leading-5', r.status === 'failed' ? 'border-danger-line' : 'border-line')}>
        <Hand className={cn('mt-0.5 size-3.5 shrink-0', r.status === 'failed' ? 'text-danger-text' : 'text-success-text')} aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="block text-xs text-muted">
            <strong className="font-semibold text-fg-2">Checked by hand by {who}</strong>, {ago(r.checkedAt)}
          </span>
          <span className="text-fg">{r.status === 'failed' ? (r.checkNote || 'Found a problem.') : (r.checkNote || 'It works.')}</span>
        </span>
      </div>
    );
  }
  if (!waiting) return null;
  return (
    <div className="flex flex-col gap-3 rounded-[10px] border border-line px-3.5 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-[13px] text-fg-2">
          <Hand className="size-4 text-accent-text" aria-hidden="true" />
          {assignee
            ? <><Avatar label={names[assignee] || '?'} size={20} /><span><strong className="font-semibold text-fg">{mine ? 'You' : (names[assignee] || 'A teammate')}</strong> {mine ? 'check' : 'checks'} this by hand. A browser can’t.</span></>
            : <span>A person checks this by hand; a browser can’t. Anyone can mark it.</span>}
        </span>
      </div>
      {isLatest && mode !== 'problem' && (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant={mine ? 'primary' : 'secondary'} loading={busy} onClick={() => answer('works')}>
            {!busy && <Check aria-hidden="true" />}It works
          </Button>
          <Button size="sm" onClick={() => setMode('problem')}><X aria-hidden="true" />Found a problem</Button>
        </div>
      )}
      {mode === 'problem' && (
        <div className="flex flex-col gap-2.5">
          <Field label="What was wrong" hint="The developer reads this as the result. Say what you did and what you saw.">
            <Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} autoFocus />
          </Field>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="primary" loading={busy} disabled={!note.trim()} onClick={() => answer('problem')}>Save as failed</Button>
            <Button size="sm" variant="subtle" onClick={() => { setMode(null); setError(null); }}>Cancel</Button>
          </div>
        </div>
      )}
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
    </div>
  );
}

export function HandForm({ issueKey, runId, position, onCancel, onDone }) {
  const [query, setQuery] = useState('');
  const [people, setPeople] = useState(null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      searchUsers(issueKey, query).then((res) => { if (live) setPeople(res.users); }).catch((e) => { if (live) setError(e.message); });
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [issueKey, query]);
  const hand = async (accountId, name) => {
    setBusy(accountId || 'anyone');
    try { await handToPerson(runId, position, accountId); onDone?.(name); } catch (e) { setError(e.message); setBusy(null); }
  };
  return (
    <div className="flex flex-col gap-2.5 rounded-[10px] border border-line px-3.5 py-3">
      <span className="text-[13px] font-semibold">Who checks this by hand?</span>
      <p className="m-0 text-xs text-muted">TestNinja mentions them on the work item. Until they answer, the check waits and approval needs a reason, as for any unverified check.</p>
      <div className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
        <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search people" className="pl-8" autoFocus aria-label="Search people" />
      </div>
      <ul className="m-0 flex max-h-56 list-none flex-col overflow-auto p-0">
        {(people || []).map((u) => (
          <li key={u.accountId}>
            <button type="button" disabled={Boolean(busy)} onClick={() => hand(u.accountId, u.name)}
              className="flex w-full items-center gap-2.5 rounded-lg border-0 bg-transparent px-2 py-1.5 text-left text-[13px] text-fg hover:bg-muted-bg disabled:opacity-60">
              <Avatar label={u.name || '?'} size={24} />{u.name}{busy === u.accountId && <span className="ml-auto text-xs text-muted">Handing over…</span>}
            </button>
          </li>
        ))}
        {people && !people.length && <li className="px-2 py-1.5 text-[13px] text-muted">Nobody found who can work on this work item.</li>}
      </ul>
      <div className="flex items-center gap-2">
        <Button size="sm" disabled={Boolean(busy)} loading={busy === 'anyone'} onClick={() => hand(null, null)}>
          {busy !== 'anyone' && <UserRound aria-hidden="true" />}Anyone on the team
        </Button>
        <Button size="sm" variant="subtle" onClick={onCancel}>Cancel</Button>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
    </div>
  );
}
