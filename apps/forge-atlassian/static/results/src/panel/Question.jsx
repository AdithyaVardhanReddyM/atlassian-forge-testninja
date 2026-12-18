// A question TestNinja asked on this work item because it could not go on by itself
// (backend questions.py), at the top of the panel until someone answers it:
//   criteria  no acceptance criteria: the drafted ones, editable; "Use these and test" writes
//             them into the description and starts the run
//   preview   no address to test the pull request on: give it, and testing starts there
//   sign_in   checks need a sign-in: a link to the one-time secure form is in TestNinja's
//             comment on the work item (credentials never go into Jira)
import React, { useState } from 'react';
import { CircleHelp, KeyRound, Link2, Play, X } from 'lucide-react';
import { answerQuestion, dismissQuestion } from '../api.js';
import { useUserNames } from '@/lib/users';
import { ago } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Switch, Textarea } from '@/components/ui/controls';
import { Message } from '@/components/kit';

const TITLE = {
  criteria: 'TestNinja needs acceptance criteria',
  preview: 'TestNinja needs an address to test',
  sign_in: 'TestNinja needs a sign-in',
  sign_in_wrong: 'TestNinja could not sign in',
};

export default function Question({ question: q, me, onDone }) {
  const [draft, setDraft] = useState((q.draft?.criteria || []).join('\n'));
  const [write, setWrite] = useState(true);
  const [address, setAddress] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const names = useUserNames([q.askedOf]);
  const who = q.askedOf === me ? 'you' : (names[q.askedOf] || 'a teammate');
  const lines = draft.split('\n').map((s) => s.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean);

  const act = async (fn) => {
    setBusy(true);
    try { await fn(); setError(null); onDone?.(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <Card className="shadow-card">
      <div className="flex flex-col gap-3.5 p-5">
        <div className="flex items-start gap-3">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-full border border-line text-accent-text [&_svg]:size-[18px]">
            {q.kind === 'sign_in' ? <KeyRound aria-hidden="true" /> : q.kind === 'preview' ? <Link2 aria-hidden="true" /> : <CircleHelp aria-hidden="true" />}
          </span>
          <div className="min-w-0 flex-1">
            <h3 className="m-0 text-[15px] font-semibold leading-6">{TITLE[q.kind === 'sign_in' && q.draft?.accountId ? 'sign_in_wrong' : q.kind]}</h3>
            <p className="m-0 text-[13px] text-muted">
              Asked {who} on this work item {ago(q.createdAt)}. It starts testing as soon as it has the answer, here or as a reply to its comment.
            </p>
          </div>
          <Button variant="subtle" size="icon-sm" aria-label="Dismiss the question"
            onClick={() => act(() => dismissQuestion(q.id))}><X /></Button>
        </div>

        {q.kind === 'criteria' && (
          <>
            <Field label="What TestNinja would test" hint="From the work item and its linked pages. One per line; edit freely.">
              <Textarea rows={Math.min(8, Math.max(3, lines.length + 1))} value={draft} onChange={(e) => setDraft(e.target.value)} />
            </Field>
            <label className="flex items-center gap-2.5 text-[13px] text-fg-2">
              <Switch checked={write} onCheckedChange={setWrite} aria-label="Add them to the description" />
              Add them to the description under “Acceptance criteria”
            </label>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="primary" loading={busy} disabled={!lines.length}
                onClick={() => act(() => answerQuestion(q.id, { criteria: lines, write }))}>
                {!busy && <Play className="fill-current" aria-hidden="true" />}Use {lines.length === 1 ? 'this' : `these ${lines.length}`} and test
              </Button>
            </div>
          </>
        )}

        {q.kind === 'preview' && (
          <>
            {q.detail && <p className="m-0 text-[13px] text-fg-2">{q.detail}</p>}
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); act(() => answerQuestion(q.id, { previewUrl: address.trim() })); }}>
              <Field label="Where the pull request runs" className="min-w-[240px] flex-1">
                <Input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="https://" mono />
              </Field>
              <Button type="submit" variant="primary" loading={busy} disabled={!/^https?:\/\/\S+\.\S+/.test(address.trim())}>
                {!busy && <Play className="fill-current" aria-hidden="true" />}Test here
              </Button>
            </form>
          </>
        )}

        {q.kind === 'sign_in' && (q.draft?.accountId ? (
          <p className="m-0 text-[13px] leading-5 text-fg-2">
            The app did not accept the sign-in for {q.draft.accountLabel || 'the test account'}: “{q.detail}”.
            TestNinja’s comment on this work item links a one-time secure form to correct the username or password,
            so the password never goes into Jira. A site admin can also fix it under TestNinja settings, Test accounts. The blocked checks are tested again as soon as it is saved.
          </p>
        ) : (
          <p className="m-0 text-[13px] leading-5 text-fg-2">
            {q.draft?.blocked ? `${q.draft.blocked[0].toUpperCase()}${q.draft.blocked.slice(1)}` : 'Some checks'} could not be verified: “{q.detail}”.
            TestNinja’s comment on this work item links a one-time secure form for {q.draft?.role || 'a test user'}’s sign-in,
            so the password never goes into Jira. A site admin can also add it under TestNinja settings, Test accounts. The blocked checks are tested again as soon as it is saved.
          </p>
        ))}
        {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      </div>
    </Card>
  );
}
