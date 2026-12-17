// TestNinja dashboard gadgets (jira:dashboardGadget), one module per kind:
//   testninja-gadget-awaiting  pull requests waiting for a reviewer
//   testninja-gadget-failed    work items failing in the open sprint (or recent days)
//   testninja-gadget-passrate  first-run and current pass rate by sprint
//   testninja-gadget-merged    pull requests merged without a run or an approval
//   testninja-gadget-quality   the quality report, compact: four tiles and the run history
// The edit view (entryPoint "edit") narrows a gadget to one project and a number of days.
import React, { useEffect, useState } from 'react';
import { view } from '@forge/bridge';
import { getDashboard, getQuality } from '../api.js';
import Report from './Report.jsx';
import { ago } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Field, Input } from '@/components/ui/controls';
import { Message, Skeleton } from '@/components/kit';
import { Empty, IssueLink, ListCard, Row } from './common.jsx';

const KINDS = {
  'testninja-gadget-awaiting': 'awaiting',
  'testninja-gadget-failed': 'failed',
  'testninja-gadget-passrate': 'passrate',
  'testninja-gadget-merged': 'merged',
  'testninja-gadget-quality': 'quality',
};

export default function Gadget({ moduleKey, context }) {
  const kind = KINDS[moduleKey] || 'awaiting';
  const config = context?.extension?.gadgetConfiguration || {};
  if (context?.extension?.entryPoint === 'edit') return <GadgetEdit kind={kind} config={config} />;
  return <GadgetView kind={kind} config={config} />;
}

function GadgetEdit({ kind, config }) {
  const [project, setProject] = useState(config.project || '');
  const [days, setDays] = useState(String(config.days || (kind === 'quality' ? 30 : 14)));
  const save = () => view.submit({ project: project.trim().toUpperCase(), days: Number(days) || 14 });
  return (
    <div className="flex flex-col gap-3 bg-surface p-4 text-fg">
      <Field label="Project key" optional hint="Leave empty for every project.">
        <Input value={project} onChange={(e) => setProject(e.target.value)} placeholder="KAN" />
      </Field>
      {(kind === 'failed' || kind === 'merged' || kind === 'quality') && (
        <Field label="Days to look back" hint={kind === 'failed' ? 'Used when there is no open sprint.' : undefined}>
          <Input type="number" min="1" max="180" value={days} onChange={(e) => setDays(e.target.value)} />
        </Field>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="primary" size="sm" onClick={save}>Save</Button>
      </div>
    </div>
  );
}

function GadgetView({ kind, config }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    const load = kind === 'quality'
      ? getQuality(config.project || null, Math.max(7, Number(config.days) || 30))
      : getDashboard(kind, { project: config.project || null, days: config.days || 14 });
    load.then(setData).catch((e) => setError(e.message));
  }, [kind, config.project, config.days]);
  if (error) return <div className="p-3"><Message tone="danger" title="TestNinja could not load">{error}</Message></div>;
  if (!data) return <div className="flex flex-col gap-2 p-3"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" /></div>;
  const site = data.site;
  if (kind === 'quality') return <div className="bg-surface p-2 text-fg"><Report data={data} compact /></div>;
  return (
    <div className="bg-surface p-1 text-fg">
      {kind === 'passrate' ? <PassRate sprints={data.sprints} /> : (
        <ListCard className="border-0">
          {(data.items || []).length === 0 && <Empty>{EMPTY[kind]}</Empty>}
          {(data.items || []).map((i, n) => (
            <Row key={`${i.key}-${n}`}>
              <IssueLink site={site} issueKey={i.key} />
              <span className="min-w-0 flex-1 truncate text-fg-2">{i.issueSummary || i.title}</span>
              {kind === 'awaiting' && <span className="shrink-0 text-xs text-muted">#{i.pullRequest}, waiting {ago(i.waitingSince).replace(' ago', '')}</span>}
              {kind === 'failed' && <span className="shrink-0 text-xs font-semibold text-danger-text">{i.failed.length ? `${i.failed.length} failed` : `${i.couldNotVerify.length} unverified`}</span>}
              {kind === 'merged' && <span className="shrink-0 text-xs text-warning-text">{i.reason}</span>}
            </Row>
          ))}
        </ListCard>
      )}
    </div>
  );
}

const EMPTY = {
  awaiting: 'Nothing is waiting for a review.',
  failed: 'Nothing is failing.',
  merged: 'Every merged pull request was tested and approved.',
};

function PassRate({ sprints }) {
  if (!sprints?.length) return <Empty>No sprints with TestNinja runs yet.</Empty>;
  return (
    <div className="flex flex-col gap-3 p-3">
      <div className="flex items-center gap-4 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5"><i className="h-2 w-3 rounded-sm bg-success" aria-hidden="true" />Passing now</span>
        <span className="inline-flex items-center gap-1.5"><i className="h-2 w-3 rounded-sm bg-faint" aria-hidden="true" />Passed on the first run</span>
      </div>
      <ul className="m-0 flex list-none flex-col gap-3 p-0">
        {sprints.map((s) => (
          <li key={s.id} className="flex flex-col gap-1">
            <div className="flex items-baseline justify-between gap-2 text-[13px]">
              <span className="truncate font-medium">{s.name}{s.state === 'active' && <span className="ml-1.5 text-xs font-normal text-muted">current</span>}</span>
              <span className="shrink-0 text-xs text-muted">{s.tested} of {s.items} tested</span>
            </div>
            <Bar value={s.passRate} className="bg-success" label={`${s.name}: ${s.passRate ?? 0}% passing now`} />
            <Bar value={s.firstRunRate} className="bg-faint" label={`${s.name}: ${s.firstRunRate ?? 0}% passed on the first run`} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function Bar({ value, className, label }) {
  return (
    <div className="flex items-center gap-2" role="img" aria-label={label}>
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted-bg">
        <span className={`block h-full rounded-full ${className}`} style={{ width: `${value || 0}%` }} />
      </div>
      <span className="w-9 shrink-0 text-right text-xs tabular-nums text-fg-2">{value == null ? '-' : `${value}%`}</span>
    </div>
  );
}
