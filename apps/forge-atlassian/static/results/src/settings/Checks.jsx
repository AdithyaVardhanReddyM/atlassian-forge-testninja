// Page checks: after the criteria, TestNinja checks every page the tester visited for visual
// changes against the pull request's target branch (or an address set here), and audits it for
// accessibility against a WCAG level. This tab turns each on or off, sets the level, the address
// runs without a pull request are compared with, and whether new serious accessibility issues
// need a reason to approve (like a failure new in the pull request).
import React, { useEffect, useState } from 'react';
import { Eye, Languages, PersonStanding, ScanEye } from 'lucide-react';
import { getChecks, saveChecks } from '../api.js';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Segmented, Switch } from '@/components/ui/controls';
import { Message, Skeleton } from '@/components/kit';
import { CardHead, SectionHead } from './parts.jsx';

export default function Checks() {
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);
  useEffect(() => {
    getChecks().then((s) => { setSaved(s); setDraft(s); }).catch((e) => setError(e.message));
  }, []);
  if (!draft) {
    return (
      <div className="flex flex-col gap-5">
        <SectionHead title="Page checks">Visual changes and accessibility of every page the tester visits.</SectionHead>
        {error ? <Message tone="danger" title="That didn’t work">{error}</Message> : <Skeleton className="h-[320px] rounded-[18px]" />}
      </div>
    );
  }
  const set = (k) => (v) => { setDraft((d) => ({ ...d, [k]: v })); setDone(false); };
  const changed = ['visual', 'a11y', 'standard', 'compareAddress', 'gate', 'uiReview', 'l10n'].some((k) => (draft[k] ?? null) !== (saved[k] ?? null));
  const save = async () => {
    setBusy(true);
    try {
      const s = await saveChecks({ visual: draft.visual, a11y: draft.a11y, standard: draft.standard, compareAddress: (draft.compareAddress || '').trim() || null, gate: draft.gate, uiReview: draft.uiReview !== false, l10n: draft.l10n || 'auto' });
      setSaved(s); setDraft(s); setError(null); setDone(true);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Page checks" action={<Button variant="primary" disabled={!changed} loading={busy} onClick={save}>{done && !changed ? 'Saved' : 'Save'}</Button>}>
        After testing the criteria, TestNinja opens every page it visited again and looks it over: how it changed, how accessible it is, what a careful tester would flag, and how it reads in another language or country.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><Eye className="size-4 text-muted" aria-hidden="true" />Visual changes</span>}
          action={<Switch checked={draft.visual} onCheckedChange={set('visual')} aria-label="Check visual changes" />}>
          Full-page screenshots of each page next to the same page on the pull request’s target branch, at the same screen size. Changed areas are boxed, and TestNinja says which ones the work item explains. Reviewers accept a change as the new look or reject it.
        </CardHead>
        {draft.visual && (
          <div className="mt-5 grid gap-5 @3xl:grid-cols-2">
            <Field label="Compare runs without a pull request with" optional
              hint={draft.stagingAddress ? `Empty: the staging address in the Confluence tab, ${draft.stagingAddress}.` : 'A staging or production address. Pull requests are compared with their target branch’s preview.'}>
              <Input mono value={draft.compareAddress || ''} onChange={(e) => set('compareAddress')(e.target.value)} placeholder={draft.stagingAddress || 'https://staging.example.com'} />
            </Field>
            <p className="m-0 self-end text-[13px] leading-5 text-muted">
              Both sides are opened with the same sign-in: TestNinja copies the preview’s session to the other address, and signs in there with the run’s test account when the app asks.
            </p>
          </div>
        )}
      </Card>
      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><PersonStanding className="size-4 text-muted" aria-hidden="true" />Accessibility</span>}
          action={<Switch checked={draft.a11y} onCheckedChange={set('a11y')} aria-label="Audit accessibility" />}>
          An axe-core audit of each page on every run, with the elements, the WCAG criteria and how to fix each issue. On pull requests, issues the change brings in are told apart from ones already on the target branch.
        </CardHead>
        {draft.a11y && (
          <div className="mt-5 grid gap-5 @3xl:grid-cols-2">
            <Field label="Standard">
              <Segmented label="Standard" value={draft.standard} onChange={set('standard')} options={draft.standards.map((s) => ({ value: s.value, label: s.label }))} />
            </Field>
            <Field label="On pull requests" hint={draft.gate === 'block_new_serious' ? 'Approving needs a reason when the change brings in a critical or serious issue, as it does for a new failure.' : 'Issues are listed in Jira and on the pull request; approving is not affected.'}>
              <Segmented label="On pull requests" value={draft.gate} onChange={set('gate')}
                options={[{ value: 'report', label: 'Report only' }, { value: 'block_new_serious', label: 'New serious issues need a reason' }]} />
            </Field>
          </div>
        )}
      </Card>
      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><ScanEye className="size-4 text-muted" aria-hidden="true" />UI review</span>}
          action={<Switch checked={draft.uiReview !== false} onCheckedChange={set('uiReview')} aria-label="Review pages like a tester" />}>
          Each page looked over the way a careful tester would: typos and placeholder text, text cut off or sticking out, overlapping or misaligned elements, broken links and images, pages that scroll sideways on a phone, labels that mislead. Every problem goes on the app map, ready to file as a bug.
        </CardHead>
      </Card>
      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><Languages className="size-4 text-muted" aria-hidden="true" />Localization</span>}>
          For a run in another language or from another country: text left untranslated, several languages on one screen, prices in another country’s currency, numbers and dates in another format, translations cut off by longer words, and right-to-left languages laid out left to right.
        </CardHead>
        <div className="mt-5 grid gap-5 @3xl:grid-cols-2">
          <Field label="Check" hint={draft.l10n === 'always' ? 'Every run, against the browser’s language (English when none is set).' : draft.l10n === 'off' ? 'Not checked.' : 'Runs with a language (a preset) or from a place (Places tab).'}>
            <Segmented label="Localization" value={draft.l10n || 'auto'} onChange={set('l10n')}
              options={[{ value: 'auto', label: 'Runs in another language or place' }, { value: 'always', label: 'Every run' }, { value: 'off', label: 'Off' }]} />
          </Field>
        </div>
      </Card>
    </div>
  );
}
