// Bitbucket and Vercel.
//
// Bitbucket: workspaces where TestNinja for Bitbucket is installed. Linking one sends its pull
// requests to this Jira site: tested against their previews, approved on the work item, and
// gated by the TestNinja merge check.
// Vercel: on Bitbucket, Vercel's build status links to its dashboard rather than the preview, so
// TestNinja asks Vercel for the preview's address with this token. The token is write-only.
import React, { useEffect, useState } from 'react';
import { GitBranch, KeyRound } from 'lucide-react';
import { connectVercel, disconnectVercel, getVercel, linkWorkspace, listWorkspaces, setSelfApproval } from '../api.js';
import { ago, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Switch } from '@/components/ui/controls';
import { Message, Skeleton, StatusMark } from '@/components/kit';
import { SectionHead } from './parts.jsx';

const VERCEL_TOKENS = 'https://vercel.com/account/settings/tokens';

export default function Hosts({ onChange }) {
  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Bitbucket and Vercel">
        Pull requests come in from Bitbucket and are tested against their previews. Vercel tells TestNinja where each preview is.
      </SectionHead>
      <div className="grid items-start gap-4 @3xl:grid-cols-2">
        <Bitbucket onChange={onChange} />
        <Vercel />
      </div>
    </div>
  );
}

function ServiceHead({ icon, title, children, badge }) {
  return (
    <div className="flex items-center gap-3.5 border-b border-line px-5 py-[18px]">
      {icon}
      <div className="min-w-0 flex-1">
        <h3 className="m-0 text-[15px] font-bold leading-[22px]">{title}</h3>
        <p className="m-0 text-[13px] leading-5 text-muted">{children}</p>
      </div>
      {badge}
    </div>
  );
}

function Bitbucket({ onChange }) {
  const [workspaces, setWorkspaces] = useState(null);
  const [selfApproval, setSelf] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const show = (r) => { setWorkspaces(r.workspaces); setSelf(!!r.allowSelfApproval); onChange?.(r.workspaces.some((w) => w.linked)); };
  useEffect(() => { listWorkspaces().then(show).catch((e) => setError(e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const act = async (fn) => {
    setBusy(true);
    try { show(await fn()); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const linked = workspaces?.some((w) => w.linked);

  return (
    <Card className="overflow-hidden rounded-[18px]">
      <ServiceHead title="Bitbucket"
        icon={<span className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-line text-info-text"><GitBranch className="size-5" aria-hidden="true" /></span>}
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
        <div key={w.installationId} className="flex items-center gap-3 border-b border-line px-5 py-3.5 last:border-b-0">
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
      {linked && (
        <label className="flex cursor-pointer items-start gap-3 border-t border-line px-5 pb-[18px] pt-3.5">
          <Switch className="mt-px" checked={selfApproval} disabled={busy} onCheckedChange={(v) => act(() => setSelfApproval(v))} />
          <span className="text-[13px] leading-5">
            <span className="block text-sm font-semibold">Let authors approve their own pull requests</span>
            <span className="text-muted">For solo developers and small teams. The pull request and its merge check say when an author approved their own commit.</span>
          </span>
        </label>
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
        Finds each pull request’s preview on Bitbucket.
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
            Used only to read deployments. Vercel’s build status on Bitbucket links to its dashboard, not the preview, so TestNinja asks Vercel directly.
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
