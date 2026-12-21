// The approvals log on the TestNinja page (backend audit.py): who let which change through, on
// what evidence. Approvals (and approvals over failing checks, with the reason), change
// requests, known issues accepted, checks done by hand, disputed results, merges without
// approval, criteria confirmed, share links opened. Filter by kind and period (the page's
// project filter applies); download as CSV for change-management evidence (SOC 2, ISO 27001).
import React, { useEffect, useMemo, useState } from 'react';
import { CircleCheck, Download, ExternalLink, GitMerge, Hand, ScrollText, ShieldCheck, TriangleAlert } from 'lucide-react';
import { auditExport, getAudit } from '../api.js';
import { useUserNames } from '@/lib/users';
import { cn, openLink, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Avatar, Message, Skeleton } from '@/components/kit';
import { IssueLink, Panel, PanelEmpty, StatCard } from './common.jsx';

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
      {!data ? (
        <div className="flex flex-col gap-5">
          <div className="grid gap-4 @2xl:grid-cols-2 @5xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[112px] rounded-2xl" />)}</div>
          <Skeleton className="h-64 rounded-2xl" />
        </div>
      ) : (
        <>
          <div className="grid gap-4 @2xl:grid-cols-2 @5xl:grid-cols-4">
            <StatCard icon={<CircleCheck />} label="Approved after a pass" value={counts.approved || 0} note="Every check passed first" />
            <StatCard icon={<TriangleAlert />} label="Approved with problems" value={counts.approved_anyway || 0} tone={counts.approved_anyway ? 'warning' : null} note="Each with the approver’s reason" />
            <StatCard icon={<GitMerge />} label="Merged without approval" value={counts.merged_without_approval || 0} tone={counts.merged_without_approval ? 'danger' : null}
              note={counts.merged_without_approval ? 'Merged around TestNinja' : 'None merged around TestNinja'} />
            <StatCard icon={<Hand />} label="Checked by hand" value={counts.checked_by_hand || 0} note="Criteria a person confirmed" />
          </div>
          {data.entries.length > 0 && (
            <div className="flex items-center gap-3.5 rounded-2xl border border-line bg-surface px-5 py-4">
              <span className={cn('flex size-10 shrink-0 items-center justify-center rounded-full border border-line [&_svg]:size-5', flagged ? 'text-warning-text' : 'text-success-text')}>
                {flagged ? <TriangleAlert aria-hidden="true" /> : <ShieldCheck aria-hidden="true" />}
              </span>
              <div className="min-w-0 flex-1">
                <p className="m-0 text-[14px] font-semibold">
                  {flagged ? `${plural(flagged, 'change')} in this period ${flagged === 1 ? 'needs' : 'need'} a look` : 'Every change in this period was tested and approved'}
                </p>
                <p className="m-0 text-[13px] text-muted">
                  {flagged ? 'Approved over failing checks or merged without approval. The reasons people gave are in the log below.' : 'Or approved with a written reason. Download the log as change-management evidence for SOC 2 or ISO 27001.'}
                </p>
              </div>
            </div>
          )}
          <Panel icon={<ScrollText />} title="Log" count={data.entries.length}>
            {data.entries.length === 0 ? <PanelEmpty title="Nothing in this period">Approvals, change requests and checks by hand show up here.</PanelEmpty> : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[860px] border-collapse text-[13px] leading-5">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-muted">
                      <th className="w-[84px] px-5 py-2.5 font-medium">Time</th>
                      <th className="px-3 py-2.5 font-medium">What</th>
                      <th className="px-3 py-2.5 font-medium">Work item</th>
                      <th className="px-3 py-2.5 font-medium">Who</th>
                      <th className="px-3 py-2.5 font-medium">Reason or note</th>
                      <th className="px-5 py-2.5 font-medium">Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {byDay(data.entries).map(([dayLabel, rows]) => (
                      <React.Fragment key={dayLabel}>
                        <tr className="border-b border-line">
                          <th colSpan={6} className="bg-sunken px-5 py-2 text-left text-xs font-semibold text-fg-2">{dayLabel}</th>
                        </tr>
                        {rows.map((e, i) => {
                          const who = e.who ? (names[e.who] || 'A teammate') : null;
                          return (
                            <tr key={i} className="border-b border-line align-top last:border-0">
                              <td className="whitespace-nowrap px-5 py-3 text-muted">{new Date(e.at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}</td>
                              <td className="px-3 py-3"><Badge tone={TONE[e.kind]} size="sm">{e.kindLabel}</Badge></td>
                              <td className="whitespace-nowrap px-3 py-3">
                                {e.issueKey?.startsWith('page:') ? <span className="text-muted">A page check</span> : <IssueLink site={data.site} issueKey={e.issueKey} />}
                                {e.pullRequest && (
                                  <a href={e.prUrl || '#'} onClick={(ev) => openLink(ev, e.prUrl)} className="ml-2 inline-flex items-center gap-0.5 text-xs text-muted">
                                    {e.pullRequest}{e.prUrl && <ExternalLink className="size-3" aria-hidden="true" />}
                                  </a>
                                )}
                              </td>
                              <td className="whitespace-nowrap px-3 py-3">
                                {who ? <span className="inline-flex items-center gap-2 text-fg-2"><Avatar label={who} size={22} />{who}</span> : <span className="text-faint">TestNinja</span>}
                              </td>
                              <td className={cn('px-3 py-3', e.detail ? 'text-fg' : 'text-faint')}>{e.detail || '–'}</td>
                              <td className="px-5 py-3 text-fg-2">{e.evidence || (e.commit ? `Commit ${e.commit}` : <span className="text-faint">–</span>)}</td>
                            </tr>
                          );
                        })}
                      </React.Fragment>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

// The log's entries under a heading per day ("Friday 18 December"), newest first as sent.
function byDay(entries) {
  const groups = [];
  for (const e of entries) {
    const label = new Date(e.at).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
    const last = groups[groups.length - 1];
    if (last && last[0] === label) last[1].push(e); else groups.push([label, [e]]);
  }
  return groups;
}
