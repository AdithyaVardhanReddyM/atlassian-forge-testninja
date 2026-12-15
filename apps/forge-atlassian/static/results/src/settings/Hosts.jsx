// Code hosts: Bitbucket, GitHub and Vercel, and who may approve.
//
// Bitbucket: workspaces where TestNinja for Bitbucket is installed. Linking one sends its pull
// requests to this Jira site: tested against their previews, approved on the work item, and
// gated by the TestNinja merge check.
// GitHub: Connect GitHub installs the TestNinja GitHub App through GitHub, which signs the admin
// in and sends them back; the installation is linked only if they can manage it. Merges are
// gated by the TestNinja check, once a branch rule requires it.
// Vercel: on Bitbucket, Vercel's build status links to its dashboard rather than the preview, so
// TestNinja asks Vercel for the preview's address with this token. The token is write-only.
import React, { useEffect, useState } from 'react';
import { ExternalLink, KeyRound, Loader2 } from 'lucide-react';
import { connectGitHub, connectVercel, disconnectGitHub, disconnectVercel, getGitHub, getVercel, linkWorkspace, listWorkspaces, setPrMedia, setSelfApproval } from '../api.js';
import { ago, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Switch } from '@/components/ui/controls';
import { CopyButton, Message, Skeleton, StatusMark } from '@/components/kit';
import { Select } from '@/components/ui/select';
import { SectionHead } from './parts.jsx';

const VERCEL_TOKENS = 'https://vercel.com/account/settings/tokens';

export default function Hosts({ onChange }) {
  // null until that card has loaded, so the tab's check mark doesn't blink off on the way in.
  const [connected, setConnected] = useState({ bitbucket: null, github: null });
  const [selfApproval, setSelf] = useState(null);
  const mark = (host) => (on) => setConnected((c) => (c[host] === on ? c : { ...c, [host]: on }));
  // Tell Settings after rendering, not from inside a state update (React warns about that).
  useEffect(() => {
    const { bitbucket, github } = connected;
    if (bitbucket || github) onChange?.(true);
    else if (bitbucket === false && github === false) onChange?.(false);
  }, [connected.bitbucket, connected.github]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Code hosts">
        Pull requests come in from Bitbucket and GitHub and are tested against their previews. A Vercel token helps TestNinja find previews that only Vercel’s dashboard links to.
      </SectionHead>
      {/* Where pull requests come from: the two hosts side by side, always the same height. */}
      <Group label="Pull requests from">
        <div className="grid gap-4 @3xl:grid-cols-2">
          <Bitbucket onChange={mark('bitbucket')} onSelfApproval={setSelf} />
          <GitHub onChange={mark('github')} />
        </div>
      </Group>
      <Group label="Finding previews"><Vercel /></Group>
      {(connected.bitbucket || connected.github) && selfApproval && (
        <Group label="Pull requests">
          <Approvals {...selfApproval} />
          <CommentMedia value={selfApproval.prMedia} onSet={selfApproval.onMedia} />
        </Group>
      )}
    </div>
  );
}

// A small label over a group of cards, so the page reads as three parts.
function Group({ label, children }) {
  return (
    <div className="flex flex-col gap-2.5">
      <h3 className="m-0 text-[13px] font-semibold leading-5 text-fg-2">{label}</h3>
      {children}
    </div>
  );
}

// Brand marks, drawn white on each service's own tile so the three cards match.
const BITBUCKET_MARK = 'M.778 1.213a.768.768 0 00-.768.892l3.263 19.81c.084.5.515.868 1.022.873H19.95a.772.772 0 00.77-.646l3.27-20.03a.768.768 0 00-.768-.891zM14.52 15.53H9.522L8.17 8.466h7.561z';
const GITHUB_MARK = 'M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z';

function ServiceHead({ icon, title, children, badge }) {
  return (
    <div className="flex items-center gap-3.5 border-b border-line px-5 py-[18px]">
      {icon}
      <div className="min-w-0 flex-1">
        <h4 className="m-0 text-[15px] font-bold leading-[22px]">{title}</h4>
        <p className="m-0 text-[13px] leading-5 text-muted">{children}</p>
      </div>
      {badge}
    </div>
  );
}

function Bitbucket({ onChange, onSelfApproval }) {
  const [workspaces, setWorkspaces] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const show = (r) => {
    setWorkspaces(r.workspaces);
    onChange?.(r.workspaces.some((w) => w.linked));
    onSelfApproval?.({ allowed: !!r.allowSelfApproval, onSet: (v) => act(() => setSelfApproval(v)),
      prMedia: r.prMedia || 'private', onMedia: (v) => act(() => setPrMedia(v)) });
  };
  useEffect(() => { listWorkspaces().then(show).catch((e) => setError(e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const act = async (fn) => {
    setBusy(true);
    try { show(await fn()); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const linked = workspaces?.some((w) => w.linked);

  return (
    <Card className="overflow-hidden rounded-[18px]">
      <ServiceHead title="Bitbucket"
        icon={<span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#0052cc]"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={BITBUCKET_MARK} fill="#fff" fillRule="evenodd" /></svg></span>}
        badge={linked ? <Badge tone="success">Connected</Badge> : null}>
        Test every pull request, block merges until approved.
      </ServiceHead>
      {error && <div className="p-4"><Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message></div>}
      {workspaces === null && !error && <div className="p-5"><Skeleton className="h-10" /></div>}
      {workspaces?.length === 0 && (
        <div className="flex flex-col gap-1.5 px-5 py-4 text-[13px] leading-5 text-fg-2">
          <p className="m-0 font-medium text-fg">No workspace has TestNinja for Bitbucket yet.</p>
          <p className="m-0">Install it on your Bitbucket workspace, then come back to connect it. To block merges, turn on custom merge checks in the workspace settings.</p>
        </div>
      )}
      {workspaces?.map((w) => (
        <div key={w.installationId} className="flex items-center gap-3 border-b border-line px-5 py-3.5">
          <StatusMark tone={w.linked ? 'success' : 'empty'} size={20} />
          <div className="min-w-0 flex-1">
            <div className="font-semibold">{w.name}</div>
            <div className="text-[13px] text-muted">{w.linked ? 'Connected' : 'Not connected'}, last event {ago(w.lastSeenAt)}</div>
          </div>
          <Button size="sm" variant={w.linked ? 'secondary' : 'primary'} disabled={busy} onClick={() => act(() => linkWorkspace(w.installationId, !w.linked))}>
            {w.linked ? 'Disconnect' : 'Connect'}
          </Button>
        </div>
      ))}
      {/* Same place as the branch-rule note on the GitHub card, so the two cards line up. */}
      {workspaces?.length > 0 && (
        <p className="m-0 px-5 py-4 text-[13px] leading-5 text-muted">To block merges until a commit is approved, turn on custom merge checks in the workspace settings.</p>
      )}
    </Card>
  );
}

function Approvals({ allowed, onSet }) {
  const [busy, setBusy] = useState(false);
  return (
    // A settings row: what it does on the left, the switch on the right.
    <Card className="rounded-[18px] px-5 py-4">
      <label className="flex cursor-pointer items-center justify-between gap-6">
        <span className="min-w-0 text-[13px] leading-5">
          <span className="block text-sm font-semibold">Let authors approve their own pull requests</span>
          <span className="block max-w-[720px] text-muted">For solo developers and small teams. The pull request says when an author approved their own commit. While this is off, people approving GitHub pull requests sign in with GitHub once, so TestNinja can tell who wrote each one.</span>
        </span>
        <Switch checked={allowed} disabled={busy}
          onCheckedChange={async (v) => { setBusy(true); try { await onSet(v); } finally { setBusy(false); } }} />
      </label>
    </Card>
  );
}

const MEDIA = [
  { value: 'private', label: 'Private repositories only' },
  { value: 'always', label: 'All repositories' },
  { value: 'never', label: 'Never' },
];

// Whether the pull request comment shows a clip of each failed step and links to the recording.
function CommentMedia({ value, onSet }) {
  const [busy, setBusy] = useState(false);
  return (
    <Card className="rounded-[18px] px-5 py-4">
      <div className="flex items-center justify-between gap-6">
        <span className="min-w-0 text-[13px] leading-5">
          <span className="block text-sm font-semibold">Clips and recordings in comments</span>
          <span className="block max-w-[720px] text-muted">The pull request comment shows a short clip of each failed step and links to the recording. Anyone who can read the pull request can open them, so on a public repository that is everyone.</span>
        </span>
        <Select className="w-[230px] shrink-0" aria-label="Clips and recordings in comments" value={value} disabled={busy}
          onValueChange={async (v) => { setBusy(true); try { await onSet(v); } finally { setBusy(false); } }} options={MEDIA} />
      </div>
    </Card>
  );
}

function GitHub({ onChange }) {
  const [state, setState] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [link, setLink] = useState(null);  // the install link, for a browser signed in to GitHub
  const show = (r) => { setState(r); onChange?.(r.installations.length > 0); };
  useEffect(() => { getGitHub().then(show).catch((e) => setError(e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // After Connect opens GitHub, look for the new installation every 5 seconds for 5 minutes.
  useEffect(() => {
    if (!waiting) return undefined;
    const before = state?.installations.length || 0;
    let tries = 0;
    const timer = setInterval(async () => {
      tries += 1;
      try {
        const r = await getGitHub();
        if (r.installations.length > before) { show(r); setWaiting(false); setLink(null); }
      } catch { /* keep waiting */ }
      if (tries >= 60) setWaiting(false);
    }, 5000);
    return () => clearInterval(timer);
  }, [waiting]); // eslint-disable-line react-hooks/exhaustive-deps

  const connect = async () => {
    setBusy(true);
    try { const { url } = await connectGitHub(); setLink(url); openLink(null, url); setWaiting(true); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const disconnect = async (id) => {
    setBusy(true);
    try { show(await disconnectGitHub(id)); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const installs = state?.installations || [];

  return (
    <Card className="overflow-hidden rounded-[18px]">
      <ServiceHead title="GitHub"
        icon={<span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#17181a]"><svg width="18" height="18" viewBox="0 0 16 16" aria-hidden="true"><path d={GITHUB_MARK} fill="#fff" /></svg></span>}
        badge={installs.length ? <Badge tone="success">Connected</Badge> : null}>
        Test every pull request, require the TestNinja check to merge.
      </ServiceHead>
      {error && <div className="p-4"><Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message></div>}
      {state === null && !error && <div className="p-5"><Skeleton className="h-10" /></div>}
      {state && !state.configured && (
        <p className="m-0 px-5 py-4 text-[13px] leading-5 text-fg-2">GitHub isn’t set up on this TestNinja server yet.</p>
      )}
      {installs.map((i) => (
        <div key={i.installationId} className="flex items-center gap-3 border-b border-line px-5 py-3.5">
          <StatusMark tone={i.suspended ? 'warning' : 'success'} size={20} />
          <div className="min-w-0 flex-1">
            <div className="font-semibold">{i.account}</div>
            {/* The repository choice is what you change on GitHub, so it is the link there. */}
            <div className="text-[13px] text-muted">
              <a href={i.manageUrl} onClick={(e) => openLink(e, i.manageUrl)} title="Change this on GitHub" className="inline-flex items-center gap-1">
                {i.suspended ? 'Suspended on GitHub' : i.repositorySelection === 'all' ? 'All repositories' : 'Selected repositories'}
                <ExternalLink className="size-3" aria-hidden="true" />
              </a>
              {i.linkedAt ? ` · connected ${ago(i.linkedAt)}` : ''}
            </div>
          </div>
          <Button size="sm" disabled={busy} onClick={() => disconnect(i.installationId)}>Disconnect</Button>
        </div>
      ))}
      {state?.configured && (
        <div className="flex flex-col gap-3 px-5 py-4">
          {waiting ? (
            <div className="flex flex-col gap-2.5">
              <p className="m-0 flex items-center gap-2 text-[13px] leading-5 text-fg-2">
                <Loader2 className="size-4 shrink-0 animate-spin text-info" aria-hidden="true" />
                Finish on GitHub: choose the account and repositories, then sign in. This card updates when you’re done.
              </p>
              {link && (
                <div className="flex flex-col gap-1.5">
                  <span className="text-[13px] leading-5 text-muted">Signed in to GitHub in another browser? Open this link there. It works for 30 minutes.</span>
                  <div className="flex gap-2">
                    <Input mono readOnly value={link} onFocus={(e) => e.target.select()} aria-label="Link to connect GitHub" />
                    <CopyButton text={link} size="md" />
                  </div>
                </div>
              )}
            </div>
          ) : !installs.length && (
            <p className="m-0 text-[13px] leading-5 text-fg-2">Install TestNinja on a GitHub account or organization. GitHub asks you to sign in, then sends you back.</p>
          )}
          {installs.length > 0 && (
            <p className="m-0 text-[13px] leading-5 text-muted">To block merges until a commit is approved, add a branch rule on GitHub that requires the <b className="text-fg">TestNinja</b> check.</p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button variant={installs.length ? 'secondary' : 'primary'} size={installs.length ? 'sm' : 'md'} loading={busy && !installs.length} disabled={busy} onClick={connect}>
              {installs.length ? 'Connect another account' : 'Connect GitHub'}<ExternalLink aria-hidden="true" />
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}

function Vercel() {
  const [state, setState] = useState(null);
  const [token, setToken] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { getVercel().then(setState).catch((e) => setError(e.message)); }, []);
  const act = async (fn) => {
    setBusy(true);
    try { setState(await fn()); setToken(''); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <Card className="overflow-hidden rounded-[18px]">
      <ServiceHead title="Vercel"
        icon={<span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#17181a]"><svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 22 20H2z" fill="#fff" /></svg></span>}
        badge={state?.connected ? <Badge tone="success">Connected</Badge> : null}>
        Finds previews when Vercel links its dashboard instead.
      </ServiceHead>
      {error && <div className="p-4"><Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message></div>}
      {state === null && !error && <div className="p-5"><Skeleton className="h-10" /></div>}
      {state?.connected && (
        <>
          <div className="flex items-center gap-3 border-b border-line px-5 py-3.5">
            <StatusMark tone="success" size={20} />
            <div className="min-w-0 flex-1">
              <div className="font-semibold">{state.account}</div>
              <div className="text-[13px] text-muted">Connected {ago(state.connectedAt)}</div>
            </div>
            <Button size="sm" disabled={busy} onClick={() => act(disconnectVercel)}>Disconnect</Button>
          </div>
          <p className="m-0 px-5 pb-[18px] pt-3.5 text-[13px] leading-5 text-muted">
            Used only to read deployments. On Bitbucket, and on GitHub when a Vercel project doesn’t create GitHub deployments, Vercel’s status links to its dashboard rather than the preview, so TestNinja asks Vercel directly.
          </p>
        </>
      )}
      {state && !state.connected && (
        <form className="flex flex-col gap-3 px-5 py-4" onSubmit={(e) => { e.preventDefault(); if (token.trim()) act(() => connectVercel(token.trim())); }}>
          <Field label="Vercel access token"
            hint={<>Create one in <a href={VERCEL_TOKENS} onClick={(e) => openLink(e, VERCEL_TOKENS)}>Vercel account settings, Tokens</a>, scoped to the team that deploys your previews. Stored encrypted, used only to read deployments.</>}>
            <Input type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" placeholder="Paste a token" />
          </Field>
          <div><Button type="submit" variant="primary" disabled={!token.trim()} loading={busy}><KeyRound aria-hidden="true" />Connect Vercel</Button></div>
        </form>
      )}
    </Card>
  );
}
