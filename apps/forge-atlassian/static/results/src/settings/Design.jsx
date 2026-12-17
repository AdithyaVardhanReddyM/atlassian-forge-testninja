// Design and the app map: the team's Figma access, design checks and their merge rule, comparing
// the same check across platforms, and sending an explorer around each pull request's changes.
//
// The Figma token is checked with Figma before it is kept, sealed like test account passwords,
// and never shown again: the tab only says whose it is.
import React, { useEffect, useState } from 'react';
import { Compass, KeyRound, Smartphone } from 'lucide-react';
import { connectFigma, disconnectFigma, getDesignSettings, saveDesignSettings } from '../api.js';
import { openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Segmented, Switch } from '@/components/ui/controls';
import { AndroidLogo, AppleLogo, FigmaLogo } from '@/components/brands';
import { Message, Skeleton, StatusMark } from '@/components/kit';
import { CardHead, InlineConfirm, SectionHead } from './parts.jsx';

const TOKEN_HELP = 'https://help.figma.com/hc/en-us/articles/8085703771159-Manage-personal-access-tokens';

export default function Design() {
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    getDesignSettings().then((s) => { setSaved(s); setDraft(s); }).catch((e) => setError(e.message));
  }, []);
  if (!draft) {
    return (
      <div className="flex flex-col gap-5">
        <SectionHead title="Design and app map">Figma designs against the built app, platforms side by side, and explorers around pull requests.</SectionHead>
        {error ? <Message tone="danger" title="That didn’t work">{error}</Message> : <Skeleton className="h-[360px] rounded-[18px]" />}
      </div>
    );
  }
  const set = (k) => (v) => { setDraft((d) => ({ ...d, [k]: v })); setDone(false); };
  const changed = ['designChecks', 'gate', 'explorePrs', 'platformChecks'].some((k) => draft[k] !== saved[k]);
  const act = async (what, fn) => {
    setBusy(what);
    try { const s = await fn(); setSaved(s); setDraft((d) => ({ ...s, ...(what === 'save' ? {} : { designChecks: d.designChecks, gate: d.gate, explorePrs: d.explorePrs, platformChecks: d.platformChecks }) })); setError(null); return true; } catch (e) { setError(e.message); return false; } finally { setBusy(null); }
  };
  const save = async () => { if (await act('save', () => saveDesignSettings({ designChecks: draft.designChecks, gate: draft.gate, explorePrs: draft.explorePrs, platformChecks: draft.platformChecks }))) setDone(true); };
  const connect = async () => { if (await act('connect', () => connectFigma(token.trim()))) setToken(''); };
  const disconnect = async () => { if (await act('disconnect', () => disconnectFigma())) setConfirm(false); };
  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Design and app map" action={<Button variant="primary" disabled={!changed} loading={busy === 'save'} onClick={save}>{done && !changed ? 'Saved' : 'Save'}</Button>}>
        Compare Figma designs with the screens your team built, put the same check side by side on two platforms, and send an explorer around each pull request’s changes.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><FigmaLogo className="size-4" />Figma</span>}>
          TestNinja reads the frames your work items and the app map link to: their pictures and their layers (texts, sizes, colours). A personal access token with read-only file access is enough.
        </CardHead>
        <div className="mt-4">
          {draft.figma.connected ? (
            confirm ? (
              <InlineConfirm confirmLabel="Remove the token" busy={busy === 'disconnect'} onConfirm={disconnect} onCancel={() => setConfirm(false)}>
                Design checks stop until someone adds a token again. Linked frames stay on the map.
              </InlineConfirm>
            ) : (
              <div className="flex flex-wrap items-center gap-3 rounded-[14px] border border-line px-4 py-3">
                <StatusMark tone="success" size={18} />
                <span className="min-w-0 flex-1 text-[13px] text-fg-2"><strong className="font-semibold text-fg">Connected</strong> with {draft.figma.user || 'a Figma token'}’s token</span>
                <Button size="sm" variant="subtle" onClick={() => setConfirm(true)}>Remove</Button>
              </div>
            )
          ) : (
            <div className="grid gap-3 @3xl:grid-cols-[minmax(0,1fr)_auto] @3xl:items-end">
              <Field label="Personal access token" hint={<>In Figma: Settings, Security, Personal access tokens. Give it read access to file content. <a href={TOKEN_HELP} onClick={(e) => openLink(e, TOKEN_HELP)} className="text-link hover:underline">How</a></>}>
                <Input type="password" mono value={token} onChange={(e) => setToken(e.target.value)} placeholder="figd_…" autoComplete="off" />
              </Field>
              <Button variant="primary" loading={busy === 'connect'} disabled={token.trim().length < 20} onClick={connect} className="@3xl:mb-[22px]">{busy !== 'connect' && <KeyRound aria-hidden="true" />}Connect Figma</Button>
            </div>
          )}
        </div>
      </Card>

      <Card className="rounded-[18px] p-5">
        <CardHead title="Design checks" action={<Switch checked={draft.designChecks} onCheckedChange={set('designChecks')} aria-label="Check designs" />}>
          After the criteria, each frame the work item links to (and each frame linked to a screen the run reaches) is compared with the built screen at the frame’s width: wording, letter case, sizes, weights, colours, spacing, and texts missing on either side. Placeholder content in the design is set apart, not counted.
        </CardHead>
        {draft.designChecks && (
          <div className="mt-5 flex flex-col gap-2">
            <span className="text-[13px] font-medium text-fg">Before a pull request can be approved</span>
            <Segmented label="Design merge rule" value={draft.gate} onChange={set('gate')}
              options={[{ value: 'report', label: 'Only report differences' }, { value: 'review_drift', label: 'Differences need a review or a reason' }]} />
            <p className="m-0 text-xs leading-[18px] text-muted">With the review rule, a design with differences nobody accepted or rejected needs a reason to approve, like a failure new in the pull request.</p>
          </div>
        )}
      </Card>

      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><Smartphone className="size-4 text-muted" aria-hidden="true" />Platforms side by side</span>}
          action={<Switch checked={draft.platformChecks} onCheckedChange={set('platformChecks')} aria-label="Compare platforms" />}>
          <span className="inline-flex items-center gap-1 align-middle"><AppleLogo className="size-3.5" /><AndroidLogo className="size-3.5" /></span> When a run checks the same criterion on an iPhone and on Android (or in Chrome and another browser), the two screens are compared and the differences a user would notice called out. Each platform’s own look (a back arrow, a switch’s style) is set apart as normal, and a difference someone marks as expected is remembered for the app.
        </CardHead>
      </Card>

      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><Compass className="size-4 text-muted" aria-hidden="true" />Explore around pull requests</span>}
          action={<Switch checked={draft.explorePrs} onCheckedChange={set('explorePrs')} aria-label="Explore around pull requests" />}>
          After a pull request’s run, one explorer spends up to ten minutes on the screens the change reaches (from its blast radius): new screens and problems land on the app map and in the pull request’s comment. Off by default: each exploration uses the model like a test run.
        </CardHead>
        <p className="m-0 mt-3 text-xs text-muted">Explorations can always be started from the app map on the TestNinja page.</p>
      </Card>
    </div>
  );
}
