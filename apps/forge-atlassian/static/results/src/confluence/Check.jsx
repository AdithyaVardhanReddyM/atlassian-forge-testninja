// "Check on the app with TestNinja" for text selected on a Confluence page (confluence:contextMenu).
// A spec says "Completed tasks can be archived in one go"; this checks that sentence on the team's
// app (staging by default) in a real browser, as one acceptance criterion, and shows the result
// with its screenshot and recording. No work item is needed.
import React, { useEffect, useState } from 'react';
import { view } from '@forge/bridge';
import { MessageSquarePlus, Monitor, Play, Smartphone, Tablet } from 'lucide-react';
import { checkOptions, commentOnSentence, getCheck, startCheck } from '../api.js';
import RichText from '../RichText.jsx';
import { clock, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Field, Input, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, NinjaMark, StatusMark, STATUS } from '@/components/kit';

const SCREENS = [{ value: 'desktop', label: 'Desktop', icon: <Monitor className="size-3.5" /> },
  { value: 'tablet', label: 'Tablet', icon: <Tablet className="size-3.5" /> },
  { value: 'phone', label: 'Phone', icon: <Smartphone className="size-3.5" /> }];

export default function Check({ context }) {
  const ext = context?.extension || {};
  const [text, setText] = useState((ext.selectedText || '').trim());
  const [opts, setOpts] = useState(null);
  const [address, setAddress] = useState('');
  const [account, setAccount] = useState('default');
  const [screen, setScreen] = useState('desktop');
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  // A failed check: leave an inline comment on the sentence it came from (backend specdrift.py).
  const [commenting, setCommenting] = useState(false);
  const [commented, setCommented] = useState(false);
  const comment = async () => {
    setCommenting(true);
    try {
      await commentOnSentence(String(ext.content?.id || ''), (ext.selectedText || '').trim(), run.id);
      setCommented(true); setError(null);
    } catch (e) { setError(e.message); } finally { setCommenting(false); }
  };

  useEffect(() => {
    checkOptions().then((o) => { setOpts(o); setAddress(o.default || o.recent[0] || ''); }).catch((e) => setError(e.message));
  }, []);
  const active = run && ['queued', 'running'].includes(run.state);
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => getCheck(run.id).then((r) => setRun(r.run)).catch(() => {}), 3000);
    return () => clearInterval(id);
  }, [active, run?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const start = async () => {
    setBusy(true);
    try {
      const res = await startCheck({ pageId: String(ext.content?.id || ''), text: text.trim(), previewUrl: address.trim(),
        testAccountId: account === 'default' ? null : account, screen });
      setRun(res.run);
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const result = run?.results?.[0];
  const s = result ? STATUS[result.status] || STATUS.pending : null;
  return (
    <div className="flex min-h-full flex-col gap-3 bg-surface p-4 text-fg">
      <header className="flex items-center gap-2">
        <NinjaMark size={24} />
        <h1 className="m-0 text-[15px] font-semibold">Check on the app</h1>
      </header>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {!run ? (
        <>
          <Field label="What to check" hint="TestNinja does this in a real browser and reports what it saw."><textarea rows={2} value={text} onChange={(e) => setText(e.target.value)}
            className="w-full rounded-[10px] border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none focus:border-accent" /></Field>
          <Field label="App address" hint={opts?.default ? 'Set in TestNinja settings, under Confluence.' : 'Your staging site, or any preview address.'}>
            <Input mono value={address} onChange={(e) => setAddress(e.target.value)} placeholder="https://staging.example.com" list="tn-recent" />
          </Field>
          <datalist id="tn-recent">{(opts?.recent || []).map((u) => <option key={u} value={u} />)}</datalist>
          <div className="flex flex-wrap items-end gap-4">
            {opts?.accounts?.length > 0 && (
              <Field label="Sign in as" className="w-56">
                <Select value={account} onValueChange={setAccount} options={[{ value: 'default', label: 'Default test account' }, { value: 'none', label: 'Do not sign in' },
                  ...opts.accounts.map((a) => ({ value: a.id, label: a.label }))]} />
              </Field>
            )}
            <Field label="Screen"><Segmented value={screen} onChange={setScreen} label="Screen" options={SCREENS} /></Field>
          </div>
          <div className="mt-auto flex justify-end gap-2">
            <Button variant="subtle" onClick={() => view.close()}>Cancel</Button>
            <Button variant="primary" loading={busy} disabled={text.trim().length < 3 || !address.trim()} onClick={start}>
              <Play className="fill-current" aria-hidden="true" />Check it
            </Button>
          </div>
        </>
      ) : (
        <>
          <div className="flex items-start gap-3 rounded-[14px] border border-line p-4">
            {active ? <span className="mt-px size-[26px] shrink-0 rounded-full border-2 border-info border-t-transparent motion-safe:animate-spin" aria-hidden="true" />
              : <StatusMark tone={s?.tone} size={26} label={s?.label} />}
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold text-muted">{active ? 'Checking on ' + run.previewUrl.replace(/^https?:\/\//, '') : s?.label}</div>
              <RichText text={result?.criterion || text} className="font-semibold" />
              {!active && result?.observed && <RichText text={result.observed} className="mt-1.5 text-[13px] text-fg-2" />}
              {!active && !result?.observed && result?.blocker && <RichText text={result.blocker} className="mt-1.5 text-[13px] text-fg-2" />}
            </div>
          </div>
          {!active && (
            <div className="flex flex-wrap items-center gap-3">
              {result?.screenshotUrl && <img src={result.screenshotUrl} alt="The app when the check was judged" className="h-[120px] w-[192px] rounded-[10px] border border-line object-cover object-top" />}
              {run.evidence?.recordingUrl && (
                <Button size="sm" onClick={(e) => openLink(e, run.evidence.recordingUrl)}><Play className="fill-current" aria-hidden="true" />Recording{result?.startedAt != null ? ` from ${clock(result.startedAt)}` : ''}</Button>
              )}
              {result?.status === 'failed' && (ext.selectedText || '').trim() && (
                commented ? <span className="text-[13px] text-success-text">Commented on the sentence. It shows on the page.</span> : (
                  <Button size="sm" loading={commenting} onClick={comment}>{!commenting && <MessageSquarePlus aria-hidden="true" />}Comment on this sentence</Button>
                )
              )}
            </div>
          )}
          <div className="mt-auto flex justify-end gap-2">
            {!active && <Button onClick={() => setRun(null)}>Check something else</Button>}
            <Button variant={active ? 'subtle' : 'primary'} onClick={() => view.close()}>{active ? 'Close, keep checking' : 'Done'}</Button>
          </div>
        </>
      )}
    </div>
  );
}
