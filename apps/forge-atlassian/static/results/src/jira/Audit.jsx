// The approvals log on the TestNinja page (backend audit.py): who let which change through, on
// what evidence. Approvals (and approvals over failing checks, with the reason), change
// requests, known issues accepted, checks done by hand, disputed results, merges without
// approval, criteria confirmed, share links opened. Filter by kind and period (the page's
// project filter applies); download as CSV for change-management evidence (SOC 2, ISO 27001).
import React, { useEffect, useMemo, useState } from 'react';
import { Download, ExternalLink, ShieldCheck } from 'lucide-react';
import { auditExport, getAudit } from '../api.js';
import { useUserNames } from '@/lib/users';
import { cn, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, Skeleton } from '@/components/kit';
import { Empty, IssueLink } from './common.jsx';

const TONE = {
  approved: 'success', approved_anyway: 'warning', changes_requested: 'danger', accepted: 'discovery',
  checked_by_hand: 'neutral', disputed: 'warning', merged_without_approval: 'danger', criteria_confirmed: 'neutral', share_viewed: 'outline',
};

export default function Audit({ project, filter }) {
  const [days, setDays] = useState('30');
  const [kind, setKind] = useState('all');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [exporting, setExporting] = useState(false);
  const query = useMemo(() => ({ days: Number(days), project: project || null, kind: kind === 'all' ? null : kind }), [days, project, kind]);
  useEffect(() => {
    setData(null);
    getAudit(query).then(setData).catch((e) => setError(e.message));
  }, [query]);
  const names = useUserNames((data?.entries || []).map((e) => e.who));
  const download = async () => {
    setExporting(true);
    try { openLink(null, (await auditExport(query)).url); } catch (e) { setError(e.message); } finally { setExporting(false); }
  };
  const counts = data?.counts || {};
  const flagged = (counts.approved_anyway || 0) + (counts.merged_without_approval || 0);
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          {filter}
          <Segmented label="Period" value={days} onChange={setDays}
            options={[{ value: '7', label: '7 days' }, { value: '30', label: '30 days' }, { value: '90', label: '90 days' }, { value: '365', label: 'A year' }]} />
          <div className="w-56">
            <Select value={kind} onValueChange={setKind} aria-label="What to show"
              options={[{ value: 'all', label: 'Everything' }, ...Object.entries(data?.kinds || {}).map(([value, label]) => ({ value, label }))]} />
          </div>
        </div>
        <Button loading={exporting} disabled={!data?.entries?.length} onClick={download}>{!exporting && <Download aria-hidden="true" />}Download CSV</Button>
      </div>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {!data ? <Skeleton className="h-64" /> : (
        <>
          <div className="grid gap-3 @2xl:grid-cols-4">
            <Tile label="Approved after a pass" value={counts.approved || 0} />
            <Tile label="Approved with problems" value={counts.approved_anyway || 0} tone={counts.approved_anyway ? 'warning' : null} hint="With the approver’s reason" />
            <Tile label="Merged without approval" value={counts.merged_without_approval || 0} tone={counts.merged_without_approval ? 'danger' : null} />
            <Tile label="Checked by hand" value={counts.checked_by_hand || 0} />
          </div>
          {flagged === 0 && data.entries.length > 0 && (
            <p className="m-0 flex items-center gap-2 text-[13px] text-success-text"><ShieldCheck className="size-4" aria-hidden="true" />Every change in this period was tested and approved, or approved with a written reason.</p>
          )}
          <div className="overflow-hidden rounded-[14px] border border-line bg-surface">
            {data.entries.length === 0 ? <Empty>Nothing in this period.</Empty> : (
              <table className="w-full border-collapse text-[13px] leading-5">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-muted">
                    <th className="px-4 py-2.5 font-semibold">When</th>
                    <th className="px-3 py-2.5 font-semibold">What</th>
                    <th className="px-3 py-2.5 font-semibold">Work item</th>
                    <th className="px-3 py-2.5 font-semibold">Who</th>
                    <th className="px-3 py-2.5 font-semibold">Reason or note</th>
                    <th className="px-4 py-2.5 font-semibold">Evidence</th>
                  </tr>
                </thead>
                <tbody>
                  {data.entries.map((e, i) => (
                    <tr key={i} className="border-b border-line align-top last:border-0">
                      <td className="whitespace-nowrap px-4 py-2.5 text-muted">{new Date(e.at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</td>
                      <td className="px-3 py-2.5"><Badge tone={TONE[e.kind]} size="sm">{e.kindLabel}</Badge></td>
                      <td className="whitespace-nowrap px-3 py-2.5">
                        {e.issueKey?.startsWith('page:') ? <span className="text-muted">A page check</span> : <IssueLink site={data.site} issueKey={e.issueKey} />}
                        {e.pullRequest && (
                          <a href={e.prUrl || '#'} onClick={(ev) => openLink(ev, e.prUrl)} className="ml-2 inline-flex items-center gap-0.5 text-xs text-muted">
                            {e.pullRequest}{e.prUrl && <ExternalLink className="size-3" aria-hidden="true" />}
                          </a>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-fg-2">{e.who ? (names[e.who] || 'A teammate') : '-'}</td>
                      <td className={cn('px-3 py-2.5', e.detail ? 'text-fg' : 'text-faint')}>{e.detail || '-'}</td>
                      <td className="px-4 py-2.5 text-fg-2">{e.evidence || (e.commit ? `Commit ${e.commit}` : '-')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function Tile({ label, value, tone, hint }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-[14px] border border-line bg-surface px-4 py-3.5">
      <span className="text-xs font-semibold text-muted">{label}</span>
      <span className={cn('text-[26px] font-bold leading-8 tracking-[-0.02em]', tone === 'danger' ? 'text-danger-text' : tone === 'warning' ? 'text-warning-text' : 'text-fg')}>{value}</span>
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </div>
  );
}
