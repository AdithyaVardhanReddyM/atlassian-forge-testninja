// Test accounts: roles the browser can sign in as, shown as one list.
//
// Each row is one role: who it is, where it signs in, and its last sign-in check as three short
// bars (page opened, details typed, signed in). The full steps and the page's own message appear
// only when a check failed, with the fix next to them. "Test sign-in" runs that check in a real
// browser. Passwords are write-only: the form sends a new one only when typed, and the page only
// learns whether one is stored.
import React, { useCallback, useEffect, useState } from 'react';
import { Eye, EyeOff, Globe, Lock, MoreHorizontal, Pencil, Play, Plus, Star, Trash2, UserRound } from 'lucide-react';
import { checkAccount, deleteAccount, listAccounts, saveAccount } from '../api.js';
import RichText from '../RichText.jsx';
import { ago, cn, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Switch, Textarea } from '@/components/ui/controls';
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from '@/components/ui/overlays';
import { Avatar, Message, Skeleton } from '@/components/kit';
import { CardHead, InlineConfirm, SectionHead, StepTrack } from './parts.jsx';

// Columns on a wide screen: role, sign-in page, last check, actions. The header row and every
// account row are separate grids, so all four widths are fixed or fractions to keep them lined up.
const COLS = '@3xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_176px_164px]';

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
  const adding = editing && !editing.id;
  const hasAccounts = accounts?.length > 0;

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Test accounts"
        action={!editing && hasAccounts && <Button variant="primary" onClick={() => setEditing({})}><Plus aria-hidden="true" />Add account</Button>}>
        Roles the browser can sign in as. Each one is tried in a real browser, so you know it works before a run needs it.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}

      {accounts === null && !error && <Skeleton className="h-[164px] rounded-[18px]" />}
      {accounts?.length === 0 && !adding && <Empty onAdd={() => setEditing({})} />}

      {accounts && (hasAccounts || adding) && (
        <Card className="overflow-hidden rounded-[18px]">
          {adding && (
            <AccountForm account={editing} busy={busy} className={hasAccounts ? 'border-b border-line' : ''}
              onCancel={() => setEditing(null)} onSave={save} />
          )}
          {hasAccounts && (
            <div className={cn('hidden gap-5 border-b border-line px-5 py-2.5 text-xs font-medium leading-[18px] text-muted @3xl:grid', COLS)}>
              <span>Role</span><span>Signs in at</span><span>Last sign-in check</span><span />
            </div>
          )}
          <ul className="m-0 list-none p-0">
            {accounts.map((a) => (
              <li key={a.id} className="border-b border-line last:border-b-0">
                {editing?.id === a.id
                  ? <AccountForm account={a} busy={busy} onCancel={() => setEditing(null)} onSave={save} />
                  : <Row a={a} busy={busy} onEdit={() => setEditing(a)}
                      onCheck={() => act(() => checkAccount(a.id))}
                      onDefault={() => act(() => saveAccount({ ...a, password: null, isDefault: true }))}
                      onDelete={() => act(() => deleteAccount(a.id))} />}
              </li>
            ))}
          </ul>
          {/* The list's own last line: another role, with a nudge toward the ones teams forget. */}
          {!editing && hasAccounts && (
            <button type="button" onClick={() => setEditing({})}
              className="flex w-full items-center gap-3 border-0 border-t border-solid border-line bg-transparent px-5 py-3 text-left text-[13px] leading-5 text-muted transition-colors duration-150 hover:bg-muted-bg">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-full border border-dashed border-line-strong text-accent-text">
                <Plus className="size-4" aria-hidden="true" />
              </span>
              <span><span className="font-semibold text-fg">Add another role</span>, such as a viewer, a new user or someone without billing access</span>
            </button>
          )}
        </Card>
      )}

      <p className="m-0 flex items-start gap-2 text-[13px] leading-5 text-muted">
        <Lock className="mt-0.5 size-[15px]" aria-hidden="true" />
        Passwords are encrypted, handed to the browser only while a run is in progress, and never shown again. Use dedicated test users, never a real person’s account.
      </p>
    </div>
  );
}

// No accounts yet: say what that means for runs, and offer the one action.
function Empty({ onAdd }) {
  return (
    <Card className="flex flex-col items-center gap-3.5 rounded-[18px] px-6 py-10 text-center">
      <span className="flex size-11 items-center justify-center rounded-full border border-line text-muted">
        <UserRound className="size-5" aria-hidden="true" />
      </span>
      <div>
        <div className="font-semibold">No test accounts yet</div>
        <p className="m-0 mt-0.5 max-w-[440px] text-[13px] leading-5 text-muted">
          Without one, TestNinja only tests what a signed-out visitor can see. Add the roles your app has, such as a reviewer, a viewer or a new user.
        </p>
      </div>
      <Button variant="primary" onClick={onAdd}><Plus aria-hidden="true" />Add account</Button>
    </Card>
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

function Row({ a, busy, onEdit, onCheck, onDefault, onDelete }) {
  const [confirming, setConfirming] = useState(false);
  const steps = checkSteps(a);
  const failedAt = steps.findIndex((s) => s.state === 'failed');
  let url = null;
  try { url = a.loginUrl ? new URL(a.loginUrl) : null; } catch { url = null; }

  return (
    <article className="flex flex-col gap-3 px-5 py-4">
      {/* Narrow: role and actions on the first line, the rest below. Wide: four columns. */}
      <div className={cn('grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 gap-y-3', COLS)}>
        <div className="flex min-w-0 items-center gap-3 [grid-column:1] [grid-row:1]">
          <Avatar label={a.label} size={36} />
          <div className="min-w-0">
            <div className="flex min-w-0 items-center gap-2">
              <span className="truncate font-semibold">{a.label}</span>
              {a.isDefault && <Badge tone="outline" size="sm"><Star className="fill-current" aria-hidden="true" />Default</Badge>}
            </div>
            <div className="truncate text-[13px] leading-5 text-muted" title={a.notes || undefined}>
              {a.notes || (a.isDefault ? 'Picked for new runs unless someone chooses another' : 'Chosen when starting a run')}
            </div>
          </div>
        </div>

        <div className="min-w-0 [grid-column:1/-1] @3xl:[grid-column:2] @3xl:[grid-row:1]">
          {url ? (
            <a href={a.loginUrl} onClick={(e) => openLink(e, a.loginUrl)} title="Open the sign-in page"
              className="flex min-w-0 items-center gap-1.5 text-fg">
              <Lock className="size-3 text-muted" aria-hidden="true" />
              <span className="truncate font-mono text-[13px]">{url.host}{url.pathname === '/' ? '' : url.pathname}</span>
            </a>
          ) : (
            <span className="flex items-center gap-1.5 text-[13px] text-muted"><Globe className="size-3" aria-hidden="true" />Wherever the preview asks</span>
          )}
          <div className="truncate font-mono text-xs leading-5 text-muted" title={a.username}>
            {a.username}{!a.hasPassword && <span className="font-sans text-warning-text"> · no password saved</span>}
          </div>
        </div>

        <CheckSummary a={a} steps={steps} className="[grid-column:1/-1] @3xl:[grid-column:3] @3xl:[grid-row:1]" />

        <div className="flex items-center justify-end gap-1.5 [grid-column:2] [grid-row:1] @3xl:[grid-column:4]">
          <Button size="sm" disabled={busy || a.checking} loading={a.checking} onClick={onCheck}>
            {!a.checking && <Play className="fill-current" aria-hidden="true" />}{a.checking ? 'Signing in' : 'Test sign-in'}
          </Button>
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
      </div>

      {/* Only when the last check failed: where it stopped, what the page said, and the fix.
          Indented to line up with the role's name. */}
      {failedAt >= 0 && !confirming && (
        <div className="flex flex-col gap-2.5 rounded-xl border border-line px-4 py-3 @3xl:ml-12">
          <StepTrack steps={steps} className="max-w-[440px]" />
          <RichText text={a.lastLoginError} className="text-[13px] leading-5 text-fg-2" />
          <div><Button size="sm" variant="primary" onClick={onEdit}>{failedAt === 2 ? 'Update password' : 'Edit account'}</Button></div>
        </div>
      )}
      {confirming && (
        <InlineConfirm busy={busy} onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); onDelete(); }}>
          Delete “{a.label}”? Earlier runs keep their results.
        </InlineConfirm>
      )}
    </article>
  );
}

// The last check in one glance: three bars (one per step) and a short verdict.
const BAR = { done: 'bg-success', failed: 'bg-danger', todo: 'bg-line-strong', busy: 'tn-skeleton' };
const STATE_WORD = { done: 'done', failed: 'failed', todo: 'not reached', busy: 'in progress' };
const STOPPED = ['Page didn’t open', 'Couldn’t fill the form', 'Sign-in refused'];

function CheckSummary({ a, steps, className }) {
  const at = steps.findIndex((s) => s.state === 'failed');
  const [label, tone] = a.checking ? ['Signing in…', 'text-info-text']
    : at >= 0 ? [STOPPED[at], 'text-danger-text']
      : a.lastLoginOkAt ? ['Signs in', 'text-success-text'] : ['Not checked yet', 'text-muted'];
  const when = a.checking ? 'Checking now' : a.lastCheckedAt ? `Checked ${ago(a.lastCheckedAt)}` : 'Run a test sign-in';
  return (
    <div className={cn('flex min-w-0 flex-col gap-1', className)}>
      <div className="flex items-center gap-2.5">
        <span role="img" className="flex shrink-0 gap-1" aria-label={steps.map((s) => `${s.label}: ${STATE_WORD[s.state]}`).join(', ')}>
          {steps.map((s) => <span key={s.label} title={s.label} className={cn('h-1.5 w-4 rounded-full', BAR[s.state])} />)}
        </span>
        <span className={cn('truncate text-[13px] font-semibold leading-5', tone)}>{label}</span>
      </div>
      <span className="text-xs leading-4 text-muted">{when}</span>
    </div>
  );
}

function AccountForm({ account, busy, onSave, onCancel, className }) {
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
    <form className={cn('flex flex-col gap-4 p-5', className)}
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
    </form>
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
