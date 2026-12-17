// "TestNinja quality report" macro for Confluence pages: the same charts as the Report view on the
// TestNinja page in Jira, for one project (or all) and a period. TestNinja's own quality report
// page puts it above the figures it writes as tables; anyone can also insert it in a page.
import React, { useEffect, useState } from 'react';
import { view } from '@forge/bridge';
import { getQualityInConfluence } from '../api.js';
import { Button } from '@/components/ui/button';
import { Field, Input, Segmented } from '@/components/ui/controls';
import { Message, NinjaMark, Skeleton } from '@/components/kit';
import Report from '../jira/Report.jsx';

const PERIODS = [{ value: '7', label: '7 days' }, { value: '14', label: '14 days' }, { value: '30', label: '30 days' }, { value: '90', label: '90 days' }];

export default function QualityMacro({ context }) {
  const ext = context?.extension || {};
  const configuring = ext.macro && 'isConfiguring' in ext.macro;
  // Pages TestNinja writes carry the settings as the macro's parameters (guestParams).
  const config = { ...(ext.macro?.parameters || {}), ...(ext.config || {}) };
  if (configuring || ext.entryPoint === 'config') return <Config config={config} />;
  return <View config={config} />;
}

function Config({ config }) {
  const [project, setProject] = useState(config.project || '');
  const [days, setDays] = useState(String(config.days || 30));
  return (
    <div className="flex flex-col gap-4 bg-surface p-5 text-fg">
      <div className="flex items-center gap-2.5"><NinjaMark size={28} /><h1 className="m-0 text-[16px] font-semibold">TestNinja quality report</h1></div>
      <Field label="Project key" optional hint="Leave empty for every project.">
        <Input mono value={project} onChange={(e) => setProject(e.target.value)} placeholder="KAN" autoFocus />
      </Field>
      <Field label="Period"><Segmented label="Period" value={days} onChange={setDays} options={PERIODS} /></Field>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" onClick={() => view.close()}>Cancel</Button>
        <Button variant="primary" onClick={() => view.submit({ config: { project: project.trim().toUpperCase(), days } })}>Save</Button>
      </div>
    </div>
  );
}

function View({ config }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const days = Math.max(7, Number(config.days) || 30);
  useEffect(() => {
    getQualityInConfluence(config.project || null, days).then(setData).catch((e) => setError(e.message));
  }, [config.project, days]);
  if (error) return <Message tone="danger" title="TestNinja could not load this report">{error}</Message>;
  if (!data) return <div className="grid grid-cols-3 gap-3 p-1"><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /></div>;
  return (
    <div className="bg-surface p-1 text-fg">
      <div className="mb-3 flex items-center gap-2 text-[13px] text-muted">
        <NinjaMark size={20} /><span>TestNinja quality report for {config.project || 'every project'}, the last {days} days, kept up to date</span>
      </div>
      <Report data={data} />
    </div>
  );
}
