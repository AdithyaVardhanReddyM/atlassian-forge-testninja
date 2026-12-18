// The run's "more" menu in the panel: re-run with a preset, share the results with someone
// outside Jira, add them to a Confluence page, copy them as Markdown (for Slack, a pull request
// or a document), download them as a PDF or a spreadsheet (CSV).
import React, { useEffect, useState } from 'react';
import { BookOpen, ClipboardCopy, Download, FileSpreadsheet, Link2, MoreHorizontal, Palette, Search, X, BookOpenCheck } from 'lucide-react';
import { addToPage, createShare, exportRun, findPages, listShares, revokeShare } from '../api.js';
import { ago, cn, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Segmented } from '@/components/ui/controls';
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from '@/components/ui/overlays';
import { CopyButton, Message, copyText } from '@/components/kit';

const MARK = { passed: '✅', failed: '❌', could_not_verify: '⚠️', not_tested: '⏭️', overridden: '☑️', pending: '⏳' };
const WORD = { passed: 'Passed', failed: 'Failed', could_not_verify: 'Could not verify', not_tested: 'Not tested', overridden: 'Accepted', pending: 'Waiting' };

// The results as Markdown, for a Slack message, a pull request or a document.
export function resultsMarkdown(run, site) {
  const key = run.issueKey;
  const link = site ? `[${key}](${site.replace(/\/$/, '')}/browse/${key})` : key;
  const lines = [`**${link}: ${run.summary || ''}**`.trim()];
  const meta = [run.commit && `commit \`${run.commit.slice(0, 7)}\``, run.previewUrl && run.previewUrl].filter(Boolean);
  if (meta.length) lines.push(`Tested ${new Date(run.createdAt).toLocaleString()} on ${meta.join(', ')}`);
  lines.push('');
  const several = new Set(run.results.map((r) => r.screen)).size > 1;
  [...run.results].sort((a, b) => a.position - b.position).forEach((r) => {
    const where = several && r.screen ? ` _(${r.screen})_` : '';
    lines.push(`- ${MARK[r.status] || ''} ${WORD[r.status] || r.status}: ${r.criterion}${where}`);
    if (r.status === 'failed' && r.observed) lines.push(`  - Saw: ${r.observed}`);
  });
  if (run.watchUrl) lines.push('', `[Watch the recording](${run.watchUrl})`);
  return lines.join('\n');
}

export function RunMenu({ run, presets = [], busy, onRun, onShare, onAddToPage, site, onCheckSpec }) {
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const copyMarkdown = async () => {
    try { await copyText(resultsMarkdown(run, site)); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch (e) { setError(e.message); }
  };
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
          {onAddToPage && run.state === 'finished' && <MenuItem icon={<BookOpen />} onSelect={onAddToPage}>Add to a Confluence page</MenuItem>}
          {onCheckSpec && run.state === 'finished' && <MenuItem icon={<BookOpenCheck />} onSelect={onCheckSpec}>Check linked spec pages</MenuItem>}
          <MenuItem icon={<ClipboardCopy />} onSelect={copyMarkdown}>Copy as Markdown</MenuItem>
          <MenuItem icon={<Download />} onSelect={() => download('pdf')}>Download PDF report</MenuItem>
          <MenuItem icon={<FileSpreadsheet />} onSelect={() => download('csv')}>Download as CSV</MenuItem>
        </MenuContent>
      </Menu>
      {error && <span className="sr-only" role="alert">{error}</span>}
      {copied && <span className="sr-only" role="status">Copied the results as Markdown</span>}
      {copied && <span aria-hidden="true" className="text-xs text-muted">Copied</span>}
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

// Add the run's results to a Confluence page: the work item's own pages first, or any page by
// title. TestNinja appends a section (a snapshot) at the end of the page.
export function AddToPageCard({ run, issueKey, onClose }) {
  const [query, setQuery] = useState('');
  const [list, setList] = useState(null);
  const [picked, setPicked] = useState(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    const t = setTimeout(() => {
      findPages(issueKey, query.trim()).then((r) => { setList(r); setError(r.unavailable || null); }).catch((e) => setError(e.message));
    }, query ? 300 : 0);
    return () => clearTimeout(t);
  }, [issueKey, query]);
  const add = async () => {
    setBusy(true);
    try { setDone(await addToPage(issueKey, picked.id, run.id)); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const pages = [...(list?.suggested || []), ...(list?.found || []).filter((f) => !(list?.suggested || []).some((s) => s.id === f.id))];
  return (
    <Card className="flex flex-col gap-4 p-[18px]">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="m-0 text-[15px] font-semibold">Add to a Confluence page</h3>
          <p className="m-0 mt-0.5 text-[13px] text-fg-2">TestNinja adds a section at the end of the page: the summary, every criterion with its result, screenshots of failures and a link to the recording. It stays as it is now; the TestNinja results macro is the live version.</p>
        </div>
        <Button size="icon-sm" variant="subtle" aria-label="Close" onClick={onClose}><X /></Button>
      </div>
      {done ? (
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-[13px] text-fg">Added to <strong>{done.title}</strong>.</span>
          <Button size="sm" onClick={(e) => openLink(e, done.url)}><BookOpen aria-hidden="true" />Open the page</Button>
        </div>
      ) : (
        <>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
            <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a page by title" aria-label="Find a page by title" className="pl-8" autoFocus />
          </div>
          {pages.length > 0 && (
            <ul className="m-0 flex max-h-[220px] list-none flex-col overflow-auto rounded-[12px] border border-line p-1" role="listbox" aria-label="Pages">
              {pages.map((pg) => (
                <li key={pg.id}>
                  <button type="button" role="option" aria-selected={picked?.id === pg.id} onClick={() => setPicked(pg)}
                    className={cn('flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] hover:bg-muted-bg', picked?.id === pg.id && 'bg-muted-bg font-semibold')}>
                    <BookOpen className="size-4 shrink-0 text-muted" aria-hidden="true" />
                    <span className="min-w-0 flex-1 truncate">{pg.title}</span>
                    <span className="shrink-0 truncate text-xs font-normal text-muted">{pg.why || pg.space}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {list && pages.length === 0 && !error && <p className="m-0 text-[13px] text-muted">{query ? 'No pages with that title.' : 'Type part of a page title.'}</p>}
          <div className="flex justify-end">
            <Button variant="primary" disabled={!picked} loading={busy} onClick={add}>{picked ? `Add to ${picked.title.length > 32 ? `${picked.title.slice(0, 32)}…` : picked.title}` : 'Pick a page'}</Button>
          </div>
        </>
      )}
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
    </Card>
  );
}
