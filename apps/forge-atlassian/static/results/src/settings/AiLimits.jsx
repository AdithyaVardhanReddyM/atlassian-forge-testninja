// AI checks: the limits on messages TestNinja may send to a team's own AI feature (a chat, an
// assistant, AI search) while testing it. Each message can cost the team in its AI provider's
// credits, so every run shows its count before anyone presses Run, and the backend counts each
// message against these limits as it is sent.
import React, { useEffect, useState } from 'react';
import { MessagesSquare } from 'lucide-react';
import { getAiSettings, saveAiSettings } from '../api.js';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Switch } from '@/components/ui/controls';
import { Message, Skeleton } from '@/components/kit';
import { CardHead, SectionHead } from './parts.jsx';

const KEYS = ['runCap', 'dayCap', 'turnCap', 'onPullRequests', 'pullRequestCap'];

export default function AiLimits() {
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { getAiSettings().then((s) => { setSaved(s); setDraft(s); }).catch((e) => setError(e.message)); }, []);
  if (!draft) return error ? <Message tone="danger" title="That didn’t work">{error}</Message> : <Skeleton className="h-[260px] rounded-[18px]" />;
  const set = (k) => (v) => setDraft((d) => ({ ...d, [k]: typeof v === 'object' && v?.target ? Number(v.target.value) : v }));
  const changed = KEYS.some((k) => draft[k] !== saved[k]);
  const save = async () => {
    setBusy(true);
    try { const s = await saveAiSettings(Object.fromEntries(KEYS.map((k) => [k, draft[k]]))); setSaved(s); setDraft(s); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const num = (k, label, hint, max) => (
    <Field label={label} hint={hint}>
      <Input type="number" min={1} max={max} value={draft[k]} onChange={set(k)} className="w-32" />
    </Field>
  );
  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="AI checks" action={<Button variant="primary" disabled={!changed} loading={busy} onClick={save}>Save</Button>}>
        TestNinja can talk to your app’s chat, assistant or AI search the way users do, and check the rules it must follow. Every message goes to your AI and may use your provider’s credits, so it never sends one before someone presses Run, and these limits are counted message by message.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><MessagesSquare className="size-4 text-muted" aria-hidden="true" />Limits</span>}>
          {`${saved.usedToday} of ${saved.dayCap} messages sent today.`}
        </CardHead>
        <div className="mt-5 grid gap-5 @3xl:grid-cols-3">
          {num('runCap', 'Messages per run', 'A plan that needs more cannot run.', 200)}
          {num('dayCap', 'Messages per day', 'For the whole site; runs stop when it is reached.', 2000)}
          {num('turnCap', 'Messages per conversation', 'From the user, follow-ups included.', 10)}
        </div>
      </Card>
      <Card className="rounded-[18px] p-5">
        <CardHead title="On pull requests" action={<Switch checked={draft.onPullRequests} onCheckedChange={set('onPullRequests')} aria-label="Run AI checks on pull requests" />}>
          Off: AI checks run only when someone presses Run. On: after a pull request’s test run, the work item’s saved AI checks run too, within the limit below and today’s limit.
        </CardHead>
        {draft.onPullRequests && <div className="mt-5">{num('pullRequestCap', 'Messages per pull request run', 'At most the limit per run.', draft.runCap)}</div>}
      </Card>
    </div>
  );
}
