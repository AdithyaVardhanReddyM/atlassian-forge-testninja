// Test accounts: roles the browser can sign in as, shown as sign-in passes.
//
// Each pass shows the sign-in page (as a small address bar), the username, a masked password and
// the last sign-in check as three steps: page opened, details typed, signed in. "Test sign-in"
// runs that check in a real browser. Passwords are write-only: the form sends a new one only when
// typed, and the page only learns whether one is stored.
import React, { useCallback, useEffect, useState } from 'react';
import { ExternalLink, Eye, EyeOff, Globe, Lock, MoreHorizontal, Pencil, Play, Plus, Star, Trash2 } from 'lucide-react';
import { checkAccount, deleteAccount, listAccounts, saveAccount } from '../api.js';
import RichText from '../RichText.jsx';
import { ago, cn, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Switch, Textarea } from '@/components/ui/controls';
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from '@/components/ui/overlays';
import { Avatar, Message, Skeleton } from '@/components/kit';
import { CardHead, InlineConfirm, SectionHead, StepTrack } from './parts.jsx';

export default function Accounts({ accounts, setAccounts }) {
  const [editing, setEditing] = useState(null); // {} for a new account, or the account
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setAccounts((await listAccounts()).accounts); setError(null); } catch (e) { setError(e.message); }
  }, [setAccounts]);

  // While a sign-in check runs, refresh every 3 seconds until it reports.
  const checking = accounts?.some((a) => a.checking);
  useEffect(() => {
    if (!checking) return undefined;
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [checking, load]);

  const act = async (fn) => {
    setBusy(true);
    try {
      const res = await fn();
      if (res?.accounts) setAccounts(res.accounts);
      setError(null);
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const save = async (a) => { if (await act(() => saveAccount(a))) setEditing(null); };

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Test accounts"
        action={!editing && <Button variant="primary" onClick={() => setEditing({})}><Plus aria-hidden="true" />Add account</Button>}>
        Roles the browser can sign in as. Each one is tried in a real browser, so you know it works before a run needs it.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      {accounts === null && !error && (
        <div className="grid gap-4 @3xl:grid-cols-2"><Skeleton className="h-[300px] rounded-[18px]" /><Skeleton className="h-[300px] rounded-[18px]" /></div>
      )}

      {accounts && (
        <div className="grid items-start gap-4 @3xl:grid-cols-2">
          {editing && !editing.id && <AccountForm account={editing} busy={busy} onCancel={() => setEditing(null)} onSave={save} />}
          {accounts.map((a) => (editing?.id === a.id
            ? <AccountForm key={a.id} account={a} busy={busy} onCancel={() => setEditing(null)} onSave={save} />
            : <Pass key={a.id} a={a} busy={busy} onEdit={() => setEditing(a)}
                onCheck={() => act(() => checkAccount(a.id))}
                onDefault={() => act(() => saveAccount({ ...a, password: null, isDefault: true }))}
                onDelete={() => act(() => deleteAccount(a.id))} />))}
          {!editing && (
            <button type="button" onClick={() => setEditing({})}
              className="col-span-full flex min-h-[76px] items-center justify-center gap-3 rounded-[18px] border-[1.5px] border-dashed border-line-strong bg-surface px-5 text-left transition-colors duration-150 hover:bg-muted-bg">
              <span className="flex size-8 items-center justify-center rounded-[10px] border border-line-strong text-accent-text"><Plus className="size-4" aria-hidden="true" /></span>
              <span>
                <span className="block font-semibold text-fg">{accounts.length ? 'Add another role' : 'Add a test account'}</span>
                <span className="text-[13px] text-muted">
                  {accounts.length ? 'A viewer, a new user, someone without billing access' : 'Without one, TestNinja only tests what a signed-out visitor can see.'}
                </span>
              </span>
            </button>
          )}
        </div>
      )}

      <p className="m-0 flex items-start gap-2 text-[13px] leading-5 text-muted">
        <Lock className="mt-0.5 size-[15px]" aria-hidden="true" />
        Passwords are encrypted, handed to the browser only while a run is in progress, and never shown again. Use dedicated test users, never a real person’s account.
      </p>
    </div>
  );
}

// The last sign-in check as three steps. The check reports success or the page's error message,
// not which step stopped, so the failing step is read from the message: a page that would not
// load, a form that could not be filled, or (most often) a sign-in the site refused.
function checkSteps(a) {
  const labels = ['Page opened', 'Details typed', 'Signed in'];
  if (a.checking) return labels.map((label, i) => ({ label, state: i === 0 ? 'busy' : 'todo' }));
  const failedLast = a.lastLoginError && (!a.lastLoginOkAt || new Date(a.lastCheckedAt) > new Date(a.lastLoginOkAt));
  if (failedLast) {
    const msg = a.lastLoginError;
    const at = /load|reach|open|timed? ?out|not found|404|50\d|dns|refused/i.test(msg) ? 0
      : /field|form|button|captcha|two-factor|2fa|one-time|code/i.test(msg) ? 1 : 2;
    return labels.map((label, i) => ({ label, state: i < at ? 'done' : i === at ? 'failed' : 'todo' }));
  }
  if (a.lastLoginOkAt) return labels.map((label) => ({ label, state: 'done' }));
  return labels.map((label) => ({ label, state: 'todo' }));
}

function Pass({ a, busy, onEdit, onCheck, onDefault, onDelete }) {
  const [confirming, setConfirming] = useState(false);
  const steps = checkSteps(a);
  const failed = steps.some((s) => s.state === 'failed');
  const when = a.checking ? 'Checking now' : a.lastCheckedAt ? ago(a.lastCheckedAt) : 'Not checked yet';
  let host = null;
  try { host = a.loginUrl ? new URL(a.loginUrl) : null; } catch { host = null; }

  return (
    <Card as="article" className="flex flex-col gap-3.5 rounded-[18px] p-[18px]">
      <div className="flex items-center gap-3">
        <Avatar label={a.label} size={44} square />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[15px] font-bold">{a.label}</span>
            {a.isDefault && <Badge tone="outline" size="sm"><Star className="fill-current" aria-hidden="true" />Default</Badge>}
          </div>
          <div className="truncate text-[13px] text-muted">{a.notes || (a.isDefault ? 'Picked for new runs unless someone chooses another' : 'Choose it when starting a run')}</div>
        </div>
        <Menu>
          <MenuTrigger asChild>
            <Button variant="subtle" size="icon-sm" aria-label={`More for ${a.label}`}><MoreHorizontal /></Button>
          </MenuTrigger>
          <MenuContent>
            <MenuItem icon={<Pencil />} onSelect={onEdit}>Edit</MenuItem>
            {!a.isDefault && <MenuItem icon={<Star />} onSelect={onDefault}>Use by default</MenuItem>}
            <MenuSeparator />
            <MenuItem danger icon={<Trash2 />} onSelect={() => setConfirming(true)}>Delete</MenuItem>
          </MenuContent>
        </Menu>
      </div>

      {host ? (
        <a href={a.loginUrl} onClick={(e) => openLink(e, a.loginUrl)} title="Open the sign-in page"
          className="flex h-[34px] items-center gap-2 rounded-[10px] border border-line px-3 text-fg hover:bg-muted-bg hover:no-underline">
          <Lock className="size-[13px] text-muted" aria-hidden="true" />
          <span className="min-w-0 flex-1 truncate font-mono text-xs">
            <span className="text-faint">{host.protocol}//</span>{host.host}<span className="text-faint">{host.pathname === '/' ? '' : host.pathname}</span>
          </span>
          <ExternalLink className="size-3.5 text-muted" aria-hidden="true" />
        </a>
      ) : (
        <div className="flex h-[34px] items-center gap-2 rounded-[10px] border border-dashed border-line-strong px-3 text-[13px] text-muted">
          <Globe className="size-[13px]" aria-hidden="true" />Signs in wherever the preview asks
        </div>
      )}

      <dl className="m-0 grid grid-cols-2 gap-3">
        <div className="min-w-0"><dt className="text-xs leading-[18px] text-muted">Username</dt><dd className="m-0 truncate font-mono text-[13px]">{a.username}</dd></div>
        <div><dt className="text-xs leading-[18px] text-muted">Password</dt>
          <dd className="m-0 flex items-center gap-2">{a.hasPassword
            ? <><span className="text-[13px] tracking-[2px]">••••••••••</span><span className="text-xs text-muted">encrypted</span></>
            : <span className="text-[13px] text-warning-text">None saved</span>}</dd></div>
      </dl>

      <div className="flex flex-col gap-2 border-t border-line pt-3.5">
        <div className="flex justify-between text-xs leading-[18px] text-muted"><span>Sign-in check</span><span>{when}</span></div>
        <StepTrack steps={steps} />
        {failed && <RichText text={a.lastLoginError} className="text-[13px] leading-5 text-danger-text" />}
      </div>

      {confirming ? (
        <InlineConfirm busy={busy} onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); onDelete(); }}>
          Delete “{a.label}”? Earlier runs keep their results.
        </InlineConfirm>
      ) : (
        <div className="flex gap-2">
          {failed
            ? <Button size="sm" variant="primary" onClick={onEdit}>Update password</Button>
            : null}
          <Button size="sm" disabled={busy || a.checking} loading={a.checking} onClick={onCheck}>
            {!a.checking && <Play className="fill-current" aria-hidden="true" />}{a.checking ? 'Signing in' : 'Test sign-in'}
          </Button>
          {!failed && <Button size="sm" variant="subtle" onClick={onEdit}>Edit</Button>}
        </div>
      )}
    </Card>
  );
}

function AccountForm({ account, busy, onSave, onCancel }) {
  const isNew = !account.id;
  const [show, setShow] = useState(false);
  const [f, setF] = useState({
    label: account.label || '', loginUrl: account.loginUrl || '', username: account.username || '',
    password: '', notes: account.notes || '', isDefault: account.isDefault || false,
  });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const urlBad = f.loginUrl && !/^https?:\/\//.test(f.loginUrl);
  const valid = f.label.trim() && f.username.trim() && !urlBad;
  return (
    <Card as="form" className="col-span-full flex flex-col gap-4 rounded-[18px] p-5"
      onSubmit={(e) => { e.preventDefault(); if (valid) onSave({ id: account.id, ...f, password: f.password || null }); }}>
      <CardHead title={isNew ? 'Add test account' : `Edit ${account.label}`}>Use a dedicated test user, never a real person’s account.</CardHead>
      <div className="grid gap-4 @2xl:grid-cols-2">
        <Field label="Role"><Input value={f.label} onChange={set('label')} placeholder="For example: Reviewer" autoFocus /></Field>
        <Field label="Username or email"><Input value={f.username} onChange={set('username')} placeholder="qa+reviewer@example.com" autoComplete="off" /></Field>
        <Field label="Password" hint={account.hasPassword ? 'Saved. Type a new one to replace it.' : undefined}>
          <PasswordInput value={f.password} onChange={set('password')} show={show} onToggle={() => setShow(!show)} />
        </Field>
        <Field label="Sign-in page" optional error={urlBad ? 'Start it with https://' : undefined}>
          <Input value={f.loginUrl} onChange={set('loginUrl')} placeholder="https://app.example.com/login" mono />
        </Field>
        <Field label="Notes for the tester" optional wide>
          <Textarea rows={2} value={f.notes} onChange={set('notes')} placeholder="For example: use “Sign in with email”, not SSO" />
        </Field>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
        <label className="flex cursor-pointer items-center gap-2.5 text-sm">
          <Switch checked={f.isDefault} onCheckedChange={(v) => setF({ ...f, isDefault: v })} />Use for new runs by default
        </label>
        <span className="flex gap-2">
          <Button variant="subtle" onClick={onCancel}>Cancel</Button>
          <Button variant="primary" type="submit" disabled={!valid} loading={busy}>{isNew ? 'Save account' : 'Save changes'}</Button>
        </span>
      </div>
    </Card>
  );
}

// A password field with a show/hide toggle. Field passes the id through to the input.
const PasswordInput = React.forwardRef(function PasswordInput({ show, onToggle, className, ...props }, ref) {
  return (
    <span className={cn('relative block', className)}>
      <Input ref={ref} type={show ? 'text' : 'password'} autoComplete="new-password" className="pr-10" {...props} />
      <Button variant="subtle" size="icon-sm" className="absolute right-0.5 top-0.5 size-8" onClick={onToggle}
        aria-label={show ? 'Hide password' : 'Show password'}>{show ? <EyeOff /> : <Eye />}</Button>
    </span>
  );
});
