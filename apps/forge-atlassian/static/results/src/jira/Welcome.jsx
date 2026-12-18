// The first-open welcome on the TestNinja page (backend foryou.py): shown until the site has
// its first run or someone closes it. Three ways in, with what each gives:
//   Connect Bitbucket / Connect GitHub   every pull request tested on its preview (settings)
//   Try it on the sample project         sample work items and a test account, no code host
//                                        needed; then open one and press Test
import React, { useEffect, useState } from 'react';
import { router, view } from '@forge/bridge';
import { ArrowRight, Check, FlaskConical, X } from 'lucide-react';
import { listProjects, loadSample, welcomeDone } from '../api.js';
import { openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Field } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { BitbucketLogo, GitHubLogo } from '@/components/brands';
import { Message, NinjaMark } from '@/components/kit';

const GIVES = [
  'Tests each pull request on its preview, in a real browser, against the work item’s acceptance criteria.',
  'Puts each criterion’s result and the recording on the work item, and blocks the merge until someone approves.',
  'Writes its reports to Confluence, and answers in Rovo: “what failed this sprint?”',
];

export default function Welcome({ state, onClose }) {
  const [settings, setSettings] = useState(null);
  const [sample, setSample] = useState(false);
  const [projects, setProjects] = useState(null);
  const [project, setProject] = useState('');
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(null);
  const [error, setError] = useState(null);
  const [site, setSite] = useState('');
  useEffect(() => {
    view.getContext().then((c) => {
      setSite((c?.siteUrl || '').replace(/\/$/, ''));
      // The settings page's address: /jira/settings/apps/<app>/<environment>.
      const m = /extension\/([^/]+)\/([^/]+)\//.exec(c?.localId || '');
      if (m) setSettings(`${(c?.siteUrl || '').replace(/\/$/, '')}/jira/settings/apps/${m[1]}/${m[2]}`);
    }).catch(() => {});
  }, []);
  useEffect(() => {
    if (!sample || projects) return;
    listProjects().then((res) => { setProjects(res.projects); setProject(res.projects[0]?.key || ''); }).catch((e) => setError(e.message));
  }, [sample, projects]);
  const go = (path) => {
    welcomeDone().catch(() => {});
    const url = settings ? `${settings}/${path}` : null;
    if (url) router.navigate(url).catch(() => openLink(null, url));
  };
  const load = async () => {
    setBusy(true);
    try { setLoaded(await loadSample(project)); setError(null); welcomeDone().catch(() => {}); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const first = loaded?.tickets?.find((t) => /search/i.test(t.summary)) || loaded?.tickets?.[0];
  return (
    <Card className="shadow-card">
      <div className="flex flex-col gap-5 p-6">
        <div className="flex items-start gap-3.5">
          <NinjaMark size={44} />
          <div className="min-w-0 flex-1">
            <h2 className="m-0 text-[20px] font-bold leading-7 tracking-[-0.015em]">Welcome to TestNinja</h2>
            <p className="m-0 text-[13px] text-muted">Pick one way in. It takes about two minutes.</p>
          </div>
          <Button variant="subtle" size="icon-sm" aria-label="Close the welcome" onClick={() => { welcomeDone().catch(() => {}); onClose(); }}><X /></Button>
        </div>
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {GIVES.map((g) => (
            <li key={g} className="flex items-start gap-2.5 text-[13px] leading-5 text-fg-2">
              <Check className="mt-0.5 size-4 shrink-0 text-accent-text" aria-hidden="true" />{g}
            </li>
          ))}
        </ul>
        <div className="grid gap-3 @2xl:grid-cols-3">
          <Choice icon={<BitbucketLogo className="size-5" />} title={state.bitbucket ? 'Bitbucket is connected' : 'Connect Bitbucket'}
            text="Install TestNinja for Bitbucket on your workspace; pull requests get a merge check and a TestNinja card."
            action={state.bitbucket ? null : 'Connect'} onClick={() => go('hosts')} />
          <Choice icon={<GitHubLogo className="size-5" />} title={state.github ? 'GitHub is connected' : 'Connect GitHub'}
            text="Install the TestNinja GitHub App on your repositories; pull requests get a required check."
            action={state.github ? null : 'Connect'} onClick={() => go('hosts')} />
          <Choice icon={<FlaskConical className="size-5 text-accent-text" />} title="Try it on the sample project"
            text="Sample work items for a small tasks app, with its test account. No code host needed."
            action="Try it" primary onClick={() => setSample(true)} />
        </div>
        {sample && !loaded && (
          <div className="flex flex-wrap items-end gap-3 rounded-[12px] border border-line p-4">
            <Field label="Add the sample work items to" className="w-64">
              <Select value={project} onValueChange={setProject} options={(projects || []).map((p) => ({ value: p.key, label: `${p.name} (${p.key})` }))} placeholder="Pick a project" />
            </Field>
            <Button variant="primary" loading={busy} disabled={!project} onClick={load}>Add the sample work items</Button>
          </div>
        )}
        {loaded && (
          <Message tone="success" title={`Added ${loaded.tickets.length} sample work items to ${project}`}
            action={first && site ? <Button size="sm" variant="primary" onClick={(e) => openLink(e, `${site}/browse/${first.key}`)}>Open {first.key}<ArrowRight aria-hidden="true" /></Button> : null}>
            Open one and press Test in the TestNinja panel. Each has acceptance criteria and points at the sample app’s address.
          </Message>
        )}
        {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      </div>
    </Card>
  );
}

function Choice({ icon, title, text, action, onClick, primary }) {
  return (
    <div className="flex flex-col gap-2 rounded-[12px] border border-line p-4">
      <span className="flex items-center gap-2 text-[14px] font-semibold">{icon}{title}</span>
      <p className="m-0 flex-1 text-[13px] leading-5 text-muted">{text}</p>
      {action && <div><Button size="sm" variant={primary ? 'primary' : 'secondary'} onClick={onClick}>{action}<ArrowRight aria-hidden="true" /></Button></div>}
    </div>
  );
}
