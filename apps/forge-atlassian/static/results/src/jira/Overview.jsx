// "Overview" on the TestNinja page (backend dashboards.py, kind "page"): the site's state at a
// glance. Four figures on top; then what is failing and the latest runs (the wide column), and
// what waits for a reviewer and what was merged without a run or approval (the narrow one).
import React from 'react';
import { CircleCheck, GitMerge, GitPullRequest, History, XCircle } from 'lucide-react';
import { ago, cn, plural } from '@/lib/utils';
import { Badge } from '@/components/ui/controls';
import { Skeleton, StatusMark } from '@/components/kit';
import { IssueLink, Panel, PanelEmpty, ResultBar, StatCard, runResult } from './common.jsx';

export default function Overview({ data, site, filter }) {
  if (!data) {
    return (
      <div className="flex flex-col gap-5">
        <div className="grid gap-4 @2xl:grid-cols-2 @5xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[112px] rounded-2xl" />)}</div>
        <div className="grid gap-5 @5xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]"><Skeleton className="h-80 rounded-2xl" /><Skeleton className="h-80 rounded-2xl" /></div>
      </div>
    );
  }
  const runs = data.recent.map((r) => ({ ...r, result: runResult(r.statusLine, r.state) }));
  const finished = runs.filter((r) => r.result.total);
  const clean = finished.filter((r) => r.result.tone === 'success').length;
  const rate = finished.length ? Math.round((100 * clean) / finished.length) : null;
  const sprint = data.failed[0]?.scope === 'sprint' || data.failed.length === 0;
  const oldest = data.awaiting.reduce((o, i) => (!o || i.waitingSince < o ? i.waitingSince : o), null);

  return (
    <div className="flex flex-col gap-5">
      {filter && <div className="flex flex-wrap items-center justify-between gap-3">{filter}<span className="text-[13px] text-muted">The last 14 days</span></div>}
      <div className="grid gap-4 @2xl:grid-cols-2 @5xl:grid-cols-4">
        <StatCard icon={<GitPullRequest />} label="Waiting for a reviewer" value={data.awaiting.length}
          note={oldest ? `The oldest has waited ${ago(oldest).replace(' ago', '')}` : 'Nothing is waiting'} />
        <StatCard icon={<XCircle />} label={sprint ? 'Failing in the sprint' : 'Failing work items'} value={data.failed.length} tone={data.failed.length ? 'danger' : null}
          note={data.failed.length ? `${plural(data.failed.reduce((n, i) => n + i.failed.length, 0), 'criterion', 'criteria')} failed` : 'Every tested work item passes'} />
        <StatCard icon={<GitMerge />} label="Merged unchecked" value={data.merged.length} tone={data.merged.length ? 'warning' : null}
          note={data.merged.length ? 'Without a run or an approval' : 'Every merge was tested and approved'} />
        <StatCard icon={<CircleCheck />} label="Runs all clear" value={rate == null ? '–' : `${rate}%`}
          note={finished.length ? `${clean} of the last ${plural(finished.length, 'finished run')}` : 'No finished runs yet'} />
      </div>

      <div className="grid items-start gap-5 @5xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-5">
          <Panel icon={<XCircle />} title={sprint ? 'Failing in the open sprint' : 'Failing in the last 14 days'} count={data.failed.length}>
            {data.failed.length === 0 && <PanelEmpty mark="success" title="Nothing is failing">Work items tested in this period all pass.</PanelEmpty>}
            <ul className="m-0 list-none divide-y divide-line p-0">
              {data.failed.map((i) => {
                const firstFail = i.failed[0]?.criterion || i.couldNotVerify[0]?.criterion || i.summary;
                return (
                  <li key={i.key} className="flex items-start gap-3 px-5 py-3.5">
                    <StatusMark tone={i.failed.length ? 'danger' : 'warning'} size={18} className="mt-px shrink-0" />
                    <div className="min-w-0 flex-1">
                      <div className="flex min-w-0 items-baseline gap-2 text-[13px]">
                        <IssueLink site={site} issueKey={i.key} />
                        <span className="truncate font-medium text-fg">{i.issueSummary || ''}</span>
                      </div>
                      <p className="m-0 mt-0.5 line-clamp-2 text-[13px] leading-5 text-muted">{firstFail}</p>
                    </div>
                    <Badge tone={i.failed.length ? 'danger' : 'warning'} size="sm" className="mt-px shrink-0">
                      {i.failed.length ? `${i.failed.length} failed` : `${i.couldNotVerify.length} not verified`}
                    </Badge>
                  </li>
                );
              })}
            </ul>
          </Panel>

          <Panel icon={<History />} title="Latest runs" count={runs.length}>
            {runs.length === 0 ? <PanelEmpty title="No runs yet">Runs show up here as people test work items and pull requests.</PanelEmpty> : (
              <table className="w-full table-fixed border-collapse text-[13px] leading-5">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-muted">
                    <th className="px-5 py-2.5 font-medium">Work item</th>
                    <th className="hidden w-[210px] px-3 py-2.5 font-medium @3xl:table-cell">Result</th>
                    <th className="w-[110px] px-5 py-2.5 text-right font-medium">When</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.runId || `${r.key}${r.createdAt}`} className="border-b border-line last:border-0">
                      <td className="px-5 py-3">
                        <span className="flex min-w-0 items-center gap-2.5">
                          <StatusMark tone={r.result.tone} size={16} className="shrink-0" label={r.statusLine} />
                          <IssueLink site={site} issueKey={r.key} />
                          <span className="truncate text-fg-2">{r.issueSummary || r.title}</span>
                        </span>
                      </td>
                      <td className="hidden px-3 py-3 @3xl:table-cell"><ResultBar result={r.result} /></td>
                      <td className="whitespace-nowrap px-5 py-3 text-right text-xs text-muted">{ago(r.createdAt)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
        </div>

        <div className="flex min-w-0 flex-col gap-5">
          <Panel icon={<GitPullRequest />} title="Waiting for a reviewer" count={data.awaiting.length}>
            {data.awaiting.length === 0 && <PanelEmpty mark="success" title="Nothing waits for a review">Pull requests show up here once TestNinja has tested them.</PanelEmpty>}
            <ul className="m-0 list-none divide-y divide-line p-0">
              {data.awaiting.map((i) => (
                <li key={`${i.key}-${i.pullRequest}`} className="flex flex-col gap-1 px-5 py-3.5 text-[13px]">
                  <span className="flex min-w-0 items-center gap-2">
                    <IssueLink site={site} issueKey={i.key} />
                    <span className="truncate font-medium">{i.issueSummary}</span>
                  </span>
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
                    <span className="inline-flex items-center gap-1"><GitPullRequest className="size-3.5" aria-hidden="true" />#{i.pullRequest}</span>
                    {i.result && <span className="text-success-text">{i.result.replace(/\.$/, '')}</span>}
                    <span>Waiting {ago(i.waitingSince).replace(' ago', '')}</span>
                  </span>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel icon={<GitMerge />} title="Merged without a run or approval" count={data.merged.length}>
            {data.merged.length === 0 && <PanelEmpty mark="success" title="Every merge was checked">Each pull request merged in the last 14 days was tested and approved.</PanelEmpty>}
            <ul className="m-0 list-none divide-y divide-line p-0">
              {data.merged.map((i) => (
                <li key={`${i.key}-${i.pullRequest}`} className="flex items-start gap-3 px-5 py-3.5 text-[13px]">
                  <StatusMark tone="warning" size={18} className="mt-px shrink-0" />
                  <div className="min-w-0 flex-1">
                    <span className="flex min-w-0 items-center gap-2">
                      <IssueLink site={site} issueKey={i.key} />
                      <span className="truncate font-medium">#{i.pullRequest} {i.title || i.issueSummary}</span>
                    </span>
                    <span className={cn('text-xs text-warning-text')}>{i.reason}{i.mergedAt ? `, ${ago(i.mergedAt)}` : ''}</span>
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  );
}
