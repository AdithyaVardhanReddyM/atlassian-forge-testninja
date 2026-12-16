// "Create a test suite from this page" (confluence:contentAction, in the page's ⋯ menu). A spec
// or user-flow page becomes a test suite: TestNinja reads the page, explores the app at the given
// address, and proposes tests grouped by flow, each linked back to this page. The proposals are
// reviewed on the TestNinja page in Jira; the suite gets its own Confluence page with results.
import React, { useEffect, useState } from 'react';
import { view } from '@forge/bridge';
import { BookOpen, Check } from 'lucide-react';
import { saveSuite, suiteFromPageOptions } from '../api.js';
import { Button } from '@/components/ui/button';
import { Field, Input, Segmented, Textarea } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, NinjaMark } from '@/components/kit';
import { openLink } from '@/lib/utils';

// A suite name from the page title: "Checkout: product spec" -> "Checkout", "PRD - Search v2" -> "Search v2".
function suiteName(title) {
  const words = /\b(product|feature|functional|technical|design)?\s*(spec|specs|specification|requirements?|prd|brief|docs?)\b/gi;
  const name = (title || '').replace(words, '').replace(/^[\s:\-–|]+|[\s:\-–|]+$/g, '').replace(/\s{2,}/g, ' ').trim();
  return name || title || '';
}

export default function SuiteFromPage({ context }) {
  const pageId = String(context?.extension?.content?.id || '');
  const [opts, setOpts] = useState(null);
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  const [account, setAccount] = useState('');
  const [goal, setGoal] = useState('');
  const [kinds, setKinds] = useState('web');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    suiteFromPageOptions(pageId).then((o) => {
      setOpts(o);
      setName(suiteName(o.title));
      setAddress(o.address || '');
      setAccount((o.accounts.find((a) => a.isDefault) || o.accounts[0])?.id || '');
    }).catch((e) => setError(e.message));
  }, [pageId]);
  const create = async () => {
    setBusy(true);
    try {
      const res = await saveSuite({ name: name.trim(), goal: goal.trim() || null, targetUrl: address.trim(), testAccountId: account || 'none',
        kinds: kinds.split('+'), sources: [{ kind: 'confluence', id: pageId, title: opts?.title || 'This page' }], explore: true });
      setDone(res);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const okUrl = /^https?:\/\/\S+\.\S+/.test(address.trim());
  return (
    <div className="flex flex-col gap-4 p-5 text-fg">
      <div className="flex items-center gap-2.5"><NinjaMark size={28} /><span className="font-bold">Create a test suite from this page</span></div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {done ? (
        <div className="flex flex-col gap-3">
          <p className="m-0 flex items-start gap-2 text-[14px] leading-6"><Check className="mt-1 size-4 text-success-text" aria-hidden="true" />
            TestNinja is reading “{opts?.title}” and exploring {address}. Proposed tests appear on the TestNinja page in Jira in about ten minutes, ready to keep or drop.</p>
          <div className="flex justify-end gap-2">
            {opts?.jiraUrl && <Button onClick={(e) => openLink(e, opts.jiraUrl)}>Open TestNinja in Jira</Button>}
            <Button variant="primary" onClick={() => view.close()}>Done</Button>
          </div>
        </div>
      ) : (
        <>
          <p className="m-0 flex items-center gap-2 text-[13px] text-fg-2"><BookOpen className="size-4 text-muted" aria-hidden="true" />Reads “{opts?.title || 'this page'}”, then uses the app to propose tests grouped by flow.</p>
          {opts?.suites?.length > 0 && <Message tone="information" title="Already made from this page">{opts.suites.map((x) => x.name).join(', ')}. A new suite is made alongside.</Message>}
          <Field label="Suite name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="App address" hint="A build, a preview or your staging site"><Input mono value={address} onChange={(e) => setAddress(e.target.value)} placeholder="https://staging.example.com" /></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Sign in as" hint="Saved test accounts; passwords stay in TestNinja">
              <Select value={account} onValueChange={setAccount} options={[...(opts?.accounts || []).map((a) => ({ value: a.id, label: a.label })), { value: '', label: 'Don’t sign in' }]} />
            </Field>
            <Field label="Kinds of tests">
              <Segmented value={kinds} onChange={setKinds} options={[{ value: 'web', label: 'Browser' }, { value: 'api', label: 'API' }, { value: 'web+api', label: 'Both' }]} />
            </Field>
          </div>
          <Field label="Anything to focus on?" optional><Textarea rows={2} value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="For example: the error cases in section 3" /></Field>
          <div className="flex justify-end gap-2">
            <Button variant="subtle" onClick={() => view.close()}>Cancel</Button>
            <Button variant="primary" loading={busy} disabled={!name.trim() || !okUrl || !opts} onClick={create}>Create and explore</Button>
          </div>
        </>
      )}
    </div>
  );
}
