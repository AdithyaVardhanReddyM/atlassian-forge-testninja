// The run's "more" menu in the panel: re-run with a preset, share the results with someone
// outside Jira, download them as a PDF or a spreadsheet (CSV).
import React, { useEffect, useState } from 'react';
import { Download, FileSpreadsheet, Link2, MoreHorizontal, Palette, X } from 'lucide-react';
import { createShare, exportRun, listShares, revokeShare } from '../api.js';
import { ago, cn, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Field, Segmented } from '@/components/ui/controls';
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from '@/components/ui/overlays';
import { CopyButton, Message } from '@/components/kit';

export function RunMenu({ run, presets = [], busy, onRun, onShare }) {
  const [error, setError] = useState(null);
  const download = async (format) => {
    try {
      openLink(null, (await exportRun(run.id, format)).url);
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <Button size="icon" aria-label="More actions for this run" disabled={busy}><MoreHorizontal /></Button>
        </MenuTrigger>
        <MenuContent className="min-w-[230px]">
          {presets.length > 0 && (
            <>
              <div className="px-2.5 pb-1 pt-1.5 text-xs font-semibold text-muted">Re-run with a preset</div>
              {presets.map((p) => (
                <MenuItem key={p.id} icon={<Palette />} onSelect={() => onRun({ mode: 'rerun', presetId: p.id })}>{p.name}</MenuItem>
              ))}
              <MenuSeparator />
            </>
          )}
          <MenuItem icon={<Link2 />} onSelect={onShare}>Share with a link</MenuItem>
          <MenuItem icon={<Download />} onSelect={() => download('pdf')}>Download PDF report</MenuItem>
          <MenuItem icon={<FileSpreadsheet />} onSelect={() => download('csv')}>Download as CSV</MenuItem>
        </MenuContent>
      </Menu>
      {error && <span className="sr-only" role="alert">{error}</span>}
    </>
  );
}

const DAYS = [{ value: '1', label: '1 day' }, { value: '7', label: '7 days' }, { value: '30', label: '30 days' }];

export function ShareCard({ run, issueKey, onClose }) {
  const [days, setDays] = useState('7');
  const [which, setWhich] = useState('latest');
  const [links, setLinks] = useState(null);
  const [made, setMade] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => { listShares(issueKey).then((r) => setLinks(r.links)).catch((e) => setError(e.message)); }, [issueKey]);

  const make = async () => {
    setBusy(true);
    try {
      const res = await createShare(issueKey, which === 'this' ? run.id : null, Number(days));
      setMade(res.url);
      setLinks(res.links);
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const revoke = async (id) => {
    try { setLinks((await revokeShare(issueKey, id)).links); } catch (e) { setError(e.message); }
  };

  return (
    <Card className="flex flex-col gap-4 p-[18px]">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="m-0 text-[15px] font-semibold">Share these results</h3>
          <p className="m-0 mt-0.5 text-[13px] text-fg-2">Anyone with the link sees the results, screenshots and recording, read-only, until it expires. Each visit is counted.</p>
        </div>
        <Button size="icon-sm" variant="subtle" aria-label="Close" onClick={onClose}><X /></Button>
      </div>
      <div className="flex flex-wrap items-end gap-4">
        <Field label="Show">
          <Segmented value={which} onChange={setWhich} size="sm" label="Which run"
            options={[{ value: 'latest', label: 'Always the latest run' }, { value: 'this', label: 'This run only' }]} />
        </Field>
        <Field label="Expires after">
          <Segmented value={days} onChange={setDays} size="sm" label="Expires after" options={DAYS} />
        </Field>
        <Button variant="primary" loading={busy} onClick={make}><Link2 aria-hidden="true" />Create link</Button>
      </div>
      {made && (
        <div className="flex flex-wrap items-center gap-2 rounded-[10px] border border-line px-3 py-2.5">
          <code className="min-w-0 flex-1 truncate text-xs">{made}</code>
          <CopyButton text={made} label="Copy link" />
          <span className="w-full text-xs text-muted">Copy it now: TestNinja keeps only a fingerprint of the link, so it cannot show it again.</span>
        </div>
      )}
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {links && links.length > 0 && (
        <ul className="m-0 list-none divide-y divide-line overflow-hidden rounded-[12px] border border-line p-0">
          {links.map((l) => (
            <li key={l.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3.5 py-2.5 text-[13px]">
              <Link2 className={cn('size-3.5', l.active ? 'text-fg-2' : 'text-faint')} aria-hidden="true" />
              <span className={cn('font-mono text-xs', !l.active && 'text-faint line-through')}>…{l.hint}</span>
              <span className="text-fg-2">{l.runId ? 'One run' : 'Latest run'}</span>
              <span className="text-muted">
                {l.revokedAt ? `Turned off ${ago(l.revokedAt)}` : l.active ? `Expires ${new Date(l.expiresAt).toLocaleDateString()}` : 'Expired'}
              </span>
              <span className="flex-1 text-right text-muted">
                {l.views ? `Opened ${l.views === 1 ? 'once' : `${l.views} times`}, last ${ago(l.lastViewedAt)}` : 'Not opened yet'}
              </span>
              {l.active && <Button size="sm" variant="subtle" onClick={() => revoke(l.id)}>Turn off</Button>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
