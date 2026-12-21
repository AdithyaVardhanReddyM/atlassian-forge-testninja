// Test many work items at once (a dialog opened from Jira):
//   testninja-bulk-search   the issue navigator: the selected work items, or the whole search
//   testninja-bulk-sprint   a sprint's "…" menu: every work item in the sprint
//   testninja-bulk-backlog  a board's backlog: work items not done and in no open sprint
// It lists the work items with their last result, starts runs one after another in the
// background, and shows each one's progress until the dialog is closed.
import React, { useEffect, useMemo, useState } from 'react';
import { router, view } from '@forge/bridge';
import { Play } from 'lucide-react';
import { bulkPreview, bulkStart, bulkStatus, listPresets } from '../api.js';
import { Button } from '@/components/ui/button';
import { Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, NinjaMark, Skeleton } from '@/components/kit';
import { Empty, ListCard, Row } from './common.jsx';

function requestFor(moduleKey, ext) {
  if (moduleKey.endsWith('bulk-sprint')) return { sprintId: ext.sprint?.id, where: 'this sprint' };
  if (moduleKey.endsWith('bulk-backlog')) return { projectKey: ext.project?.key, where: 'the backlog' };
  const keys = Array.isArray(ext.issueKeys) ? ext.issueKeys
    : typeof ext.issueKeys === 'string' && ext.issueKeys ? ext.issueKeys.split(',') : [];
  return keys.length ? { issueKeys: keys, where: 'the selected work items' } : { jql: ext.jql, where: 'this search' };
}

// The sprint and backlog menus: Jira's platform refuses every call from these two dialogs to the
// TestNinja service ("Board data is inconsistent (board.type mismatch)", seen 21 Dec 2026 on
// company-managed scrum boards), so they open the TestNinja page with the same list instead
// (Hub.jsx renders this component at /bulk/sprint/<id> or /bulk/backlog/<project>).
export function boardPath(moduleKey, ext) {
  if (moduleKey.endsWith('bulk-sprint') && ext.sprint?.id) return `/bulk/sprint/${encodeURIComponent(ext.sprint.id)}`;
  if (moduleKey.endsWith('bulk-backlog') && ext.project?.key) return `/bulk/backlog/${encodeURIComponent(ext.project.key)}`;
  return null;
}

// The request from the TestNinja page's address (/bulk/sprint/<id>, /bulk/backlog/<project>).
export function requestFromPath(path) {
  const [, kind, id] = (path || '').split('/').filter(Boolean);
  if (kind === 'sprint' && /^\d+$/.test(id || '')) return { sprintId: Number(id), where: 'this sprint' };
  if (kind === 'backlog' && id) return { projectKey: decodeURIComponent(id), where: 'the backlog' };
  return null;
}

function HandOver({ path, context }) {
  const [error, setError] = useState(null);
  useEffect(() => {
    const m = /extension\/([^/]+)\/([^/]+)\//.exec(context?.localId || '');
    const site = (context?.siteUrl || '').replace(/\/$/, '');
    if (!m) { setError('Open the TestNinja page from the Apps menu.'); return; }
    const url = `${site}/jira/apps/${m[1]}/${m[2]}${path}`;
    router.navigate(url).catch(() => router.open(url).catch((e) => setError(e.message)));
  }, [path, context]);
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-surface p-5 text-fg">
      <NinjaMark size={36} />
      {error ? <Message tone="danger" title="That didn’t work">{error}</Message>
        : <p className="m-0 text-[14px] text-muted">Opening TestNinja…</p>}
    </div>
  );
}

export default function Bulk({ moduleKey, context, request = null, onDone = null }) {
  const ext = context?.extension || {};
  const handOver = request ? null : boardPath(moduleKey || '', ext);
  if (handOver) return <HandOver path={handOver} context={context} />;
  return <BulkList moduleKey={moduleKey} ext={ext} request={request} onDone={onDone} />;
}

function BulkList({ moduleKey, ext, request, onDone }) {
  const base = useMemo(() => request || requestFor(moduleKey, ext), [moduleKey, request]); // eslint-disable-line react-hooks/exhaustive-deps
  const close = () => (onDone ? onDone() : view.close());
  const [items, setItems] = useState(null);
  const [limit, setLimit] = useState(30);
  const [mode, setMode] = useState('run');
  const [presets, setPresets] = useState([]);
  const [preset, setPreset] = useState('none');
  const [started, setStarted] = useState(null);
  const [states, setStates] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    const { where, ...req } = base;
    bulkPreview(req).then((r) => { setItems(r.items); setLimit(r.limit); }).catch((e) => setError(e.message));
    listPresets().then((r) => setPresets(r.presets)).catch(() => {});
  }, [base]);

  useEffect(() => {
    if (!started) return undefined;
    const tick = () => bulkStatus(started).then((r) => setStates(r.states)).catch(() => {});
    tick();
    const id = setInterval(tick, 4000);
    return () => clearInterval(id);
  }, [started]);

  const start = async () => {
    setBusy(true);
    try {
      const { where, ...req } = base;
      const res = await bulkStart({ ...req, mode, presetId: preset === 'none' ? null : preset });
      setStarted(res.keys);
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const shown = started ? (items || []).filter((i) => started.includes(i.key)) : items;
  const running = started && started.filter((k) => ['queued', 'running'].includes(states[k]?.state)).length;
  return (
    <div className={onDone ? 'flex flex-col gap-4 rounded-2xl border border-line bg-surface p-6 text-fg shadow-card' : 'flex min-h-screen flex-col gap-4 bg-surface p-5 text-fg'}>
      <header className="flex items-center gap-3">
        <NinjaMark size={32} />
        <div>
          <h1 className="m-0 text-[17px] font-semibold">Test {base.where} with TestNinja</h1>
          <p className="m-0 text-[13px] text-muted">
            {started ? (running ? `${running} of ${started.length} still testing. You can close this; the runs carry on.` : 'All runs have started or finished.')
              : `Up to ${limit} work items at a time, one run each, on their pull request’s preview.`}
          </p>
        </div>
      </header>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {!started && (
        <div className="flex flex-wrap items-end gap-4">
          <Segmented value={mode} onChange={setMode} label="What to test"
            options={[{ value: 'run', label: 'Every criterion' }, { value: 'rerun_failed', label: 'Only what failed last time' }]} />
          {presets.length > 0 && (
            <div className="w-56">
              <Select value={preset} onValueChange={setPreset} aria-label="Preset"
                options={[{ value: 'none', label: 'No preset' }, ...presets.map((p) => ({ value: p.id, label: p.name }))]} />
            </div>
          )}
        </div>
      )}
      {!items ? (
        <div className="flex flex-col gap-2"><Skeleton className="h-9" /><Skeleton className="h-9" /><Skeleton className="h-9" /></div>
      ) : (
        <ListCard>
          {shown.length === 0 && <Empty>No work items here.</Empty>}
          {shown.slice(0, started ? undefined : 60).map((i, n) => {
            const st = started ? states[i.key] : i;
            const over = !started && n >= limit;
            return (
              <Row key={i.key} className={over ? 'opacity-50' : undefined}>
                <span className="w-[72px] shrink-0 font-semibold">{i.key}</span>
                <span className="min-w-0 flex-1 truncate text-fg-2">{i.summary}</span>
                <span className="shrink-0 text-xs text-muted">
                  {over ? 'Over the limit'
                    : st?.skipped ? <span className="text-warning-text">{st.skipped}</span>
                      : st?.state === 'queued' || st?.state === 'running' ? <span className="text-info-text">{st.statusLine}</span>
                        : st?.statusLine || (started ? 'Starting…' : 'Not tested yet')}
                </span>
              </Row>
            );
          })}
        </ListCard>
      )}
      <footer className={onDone ? 'flex justify-end gap-2' : 'mt-auto flex justify-end gap-2'}>
        <Button variant="subtle" onClick={close}>{started ? 'Close' : 'Cancel'}</Button>
        {!started && (
          <Button variant="primary" loading={busy} disabled={!items?.length} onClick={start}>
            <Play className="fill-current" aria-hidden="true" />Test {Math.min(items?.length || 0, limit)} work item{Math.min(items?.length || 0, limit) === 1 ? '' : 's'}
          </Button>
        )}
      </footer>
    </div>
  );
}
