// Settings > Mobile apps: the phones TestNinja tests app builds on, how builds reach it from a
// pipeline, and the builds it has.
//
// A mobile app is tested by installing its build on a cloud Android emulator and/or iPhone
// simulator. Builds arrive from the pipeline (the TestNinja step uploads the .apk or the zipped
// simulator .app for a commit), from an upload in a work item's panel, or as a download link.
import React, { useEffect, useState } from 'react';
import { FileCode2, Smartphone, Trash2 } from 'lucide-react';
import { deleteBuild, getMobileSettings, saveMobileSettings } from '../api.js';
import { ago, cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Segmented, Switch } from '@/components/ui/controls';
import { CopyButton, Message, Skeleton, StatusMark } from '@/components/kit';
import { AndroidGlyph, AppleGlyph, DeviceSelect, PLATFORMS, buildName } from '../mobile/parts.jsx';
import { CardHead, InlineConfirm, SectionHead } from './parts.jsx';

const SNIPPETS = {
  github: {
    file: '.github/workflows/mobile.yml',
    help: 'Add it after the steps that build the app. Give the .apk and the simulator .app (or a .zip of it); the step zips an .app folder itself. It never fails your build.',
    code: `- uses: AdithyaVardhanReddyM/atlassian-forge-testninja/integrations/github-action@main
  with:
    key: \${{ secrets.TESTNINJA_KEY }}
    android-build: android/app/build/outputs/apk/debug/app-debug.apk
    ios-build: ios/build/Build/Products/Debug-iphonesimulator/NinjaTasks.app`,
  },
  bitbucket: {
    file: 'bitbucket-pipelines.yml',
    help: 'Add it after the step that builds the app. Bitbucket Pipelines has no Macs, so build the iPhone simulator app elsewhere, or test Android only. It never fails your build.',
    code: `- pipe: docker://us-docker.pkg.dev/testninjs/public/testninja-report:2
  variables:
    TESTNINJA_KEY: $TESTNINJA_KEY
    ANDROID_BUILD: app/build/outputs/apk/debug/app-debug.apk`,
  },
  other: {
    file: 'any CI',
    help: 'Ask for an upload link, PUT the file to it, then say it is complete. Use a .apk for Android and a zipped simulator .app for iPhone.',
    code: `R=$(curl -sS -X POST "$TESTNINJA_URL/report/build" -H "Authorization: Bearer $TESTNINJA_KEY" \\
  -H "Content-Type: application/json" \\
  -d "{\\"fileName\\": \\"app-debug.apk\\", \\"commit\\": \\"$COMMIT\\", \\"repository\\": \\"acme/tasks\\", \\"host\\": \\"github\\"}")
curl -sS -X PUT "$(echo "$R" | jq -r .uploadUrl)" -H "Content-Type: application/vnd.android.package-archive" \\
  --upload-file app-debug.apk
curl -sS -X POST "$(echo "$R" | jq -r .completeUrl)" -H "Authorization: Bearer $TESTNINJA_KEY"`,
  },
};

export default function Mobile({ onOpenPreviews }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [tab, setTab] = useState('github');

  useEffect(() => {
    getMobileSettings().then((d) => { setData(d); setDraft(d.settings); }).catch((err) => setError(err.message));
  }, []);

  const save = async (next) => {
    setDraft(next);
    setBusy(true);
    try {
      const res = await saveMobileSettings(next);
      setData((d) => ({ ...d, settings: res.settings }));
      setSaved(true);
      setTimeout(() => setSaved(false), 1600);
      setError(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id) => {
    setBusy(true);
    try {
      await deleteBuild(id);
      setData((d) => ({ ...d, builds: d.builds.filter((b) => b.id !== id) }));
      setDeleting(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (!data && !error) return <div className="flex flex-col gap-4"><Skeleton className="h-8 w-60" /><Skeleton className="h-48 rounded-[18px]" /></div>;
  const snippet = SNIPPETS[tab];

  return (
    <div className="flex flex-col gap-6">
      <SectionHead title="Mobile apps">
        TestNinja installs your app’s build on cloud Android emulators and iPhone simulators and checks each acceptance
        criterion with real taps, typing, swipes, long presses and pinches, recording every phone.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      {draft && (
        <Card className="rounded-[18px] p-5">
          <CardHead title="Phones" className="mb-4"
            action={saved ? <span className="flex items-center gap-1.5 text-[13px] font-medium text-success-text"><StatusMark tone="success" size={15} />Saved</span> : null}>
            The device each platform uses unless a run picks another.
          </CardHead>
          <div className="grid gap-4 @2xl:grid-cols-2">
            {['android', 'ios'].map((p) => {
              const P = PLATFORMS[p];
              return (
                <div key={p} className="flex flex-col gap-2 rounded-xl border border-line p-3.5">
                  <span className="flex items-center gap-2 text-[13px] font-semibold"><P.Glyph className="size-4 text-fg-2" />{P.label}</span>
                  <DeviceSelect platform={p} device={draft.devices[p]} models={data.models[p]} osVersions={data.osVersions[p]}
                    onChange={(d) => save({ ...draft, devices: { ...draft.devices, [p]: d } })} />
                </div>
              );
            })}
          </div>
          <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-xl border border-line p-3.5">
            <Switch checked={draft.autoTest} disabled={busy} onCheckedChange={(v) => save({ ...draft, autoTest: v })} aria-label="Test pull requests on the phones" />
            <span className="flex flex-col">
              <span className="text-[13px] font-semibold">Test pull requests on the phones when their build arrives</span>
              <span className="text-xs leading-[18px] text-muted">A repository that sends builds waits for each commit’s build before testing; one that never sends builds is tested in the browser as before.</span>
            </span>
          </label>
        </Card>
      )}

      <Card className="rounded-[18px] p-5">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-4">
          <CardHead title="Send builds from your pipeline">One step after the build hands TestNinja the app for that commit.</CardHead>
          <Segmented label="CI system" value={tab} onChange={setTab}
            options={[{ value: 'github', label: 'GitHub Actions' }, { value: 'bitbucket', label: 'Bitbucket Pipelines' }, { value: 'other', label: 'Any other CI' }]} />
        </div>
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3.5 py-2.5 text-[13px] text-muted">
            {data.key
              ? <span className="flex items-center gap-2"><StatusMark tone="success" size={15} />Uses the site key ending <span className="font-mono text-xs text-fg">{data.key.hint}</span>{data.key.lastUsedAt ? `, last used ${ago(data.key.lastUsedAt)}` : ''}, saved as TESTNINJA_KEY.</span>
              : <span className="flex items-center gap-2"><StatusMark tone="warning" size={15} />The step needs the site’s key. Create it under Previews and save it as TESTNINJA_KEY.</span>}
            {onOpenPreviews && <Button size="sm" variant="subtle" onClick={onOpenPreviews}>{data.key ? 'Manage the key' : 'Create the key'}</Button>}
          </div>
          <p className="m-0 text-[13px] leading-5 text-muted">{snippet.help}</p>
          <div className="overflow-hidden rounded-xl bg-code">
            <div className="flex items-center justify-between border-b border-white/10 py-2 pl-3.5 pr-2">
              <span className="flex items-center gap-2 font-mono text-xs text-[#a3a2a1]"><FileCode2 className="size-3.5" aria-hidden="true" />{snippet.file}</span>
              <CopyButton text={snippet.code} className="h-7 border-white/15 bg-transparent text-white hover:bg-white/10" />
            </div>
            <pre className="m-0 overflow-x-auto px-4 py-3.5 font-mono [font-variant-ligatures:none] text-[12.5px] leading-5 text-[#e4e2e1]"><code>{snippet.code}</code></pre>
          </div>
        </div>
      </Card>

      <Card className="overflow-hidden rounded-[18px]">
        <div className="p-5 pb-3"><CardHead title="Builds">The newest builds TestNinja has, from every repository and upload.</CardHead></div>
        {data.builds.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-5 pb-8 pt-4 text-center">
            <Smartphone className="size-8 text-faint" strokeWidth={1.5} aria-hidden="true" />
            <p className="m-0 font-semibold">No builds yet</p>
            <p className="m-0 max-w-[420px] text-[13px] text-muted">Add the step to your pipeline, or upload a build from a work item’s TestNinja panel.</p>
          </div>
        ) : (
          <ul className="m-0 list-none divide-y divide-line border-t border-line p-0">
            {data.builds.map((b) => {
              const Glyph = b.platform === 'android' ? AndroidGlyph : AppleGlyph;
              return (
                <li key={b.id} className="flex flex-col gap-2 px-5 py-3">
                  <div className="flex items-center gap-3">
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-[9px] bg-muted-bg"><Glyph className="size-4" /></span>
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="flex items-center gap-2 truncate text-[13px] font-semibold">
                        {buildName(b)}
                        {b.state === 'failed' && <Badge tone="danger" size="sm">Can’t be used</Badge>}
                      </span>
                      <span className="truncate text-xs text-muted">
                        {[b.appId, b.repository && `${b.repository}${b.pullRequest ? ` #${b.pullRequest}` : ''}`, b.commit && `commit ${b.commit.slice(0, 7)}`,
                          b.issueKey, { pipeline: 'from the pipeline', upload: 'uploaded', link: 'from a link' }[b.source], b.createdAt && ago(b.createdAt)].filter(Boolean).join(' · ')}
                      </span>
                    </span>
                    <Button size="icon-sm" variant="subtle" aria-label={`Delete ${buildName(b)}`} onClick={() => setDeleting(b.id)}><Trash2 /></Button>
                  </div>
                  {b.problem && <p className={cn('m-0 pl-11 text-xs leading-[18px] text-danger-text')}>{b.problem}</p>}
                  {deleting === b.id && (
                    <InlineConfirm busy={busy} onCancel={() => setDeleting(null)} onConfirm={() => remove(b.id)}>
                      Delete this build? Runs that tested it keep their results.
                    </InlineConfirm>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}
