// Sample project: one click adds the Ninja Tasks demo app's test account and four work items, each
// built to show a different result, so a new site can see TestNinja work end to end.
import React, { useEffect, useState } from 'react';
import { ArrowUpRight, Plus } from 'lucide-react';
import { listProjects, loadSample } from '../api.js';
import { openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, NinjaMark, StatusMark } from '@/components/kit';
import { SectionHead } from './parts.jsx';

const TICKETS = [
  ['Add tasks with a priority', 'success', 'All clear'],
  ['Search tasks by title', 'danger', 'Needs work'],
  ['Bulk-archive completed tasks', 'warning', 'Blocked'],
];

export default function Sample({ onLoaded }) {
  const [projects, setProjects] = useState([]);
  const [project, setProject] = useState('');
  const [state, setState] = useState({ phase: 'idle' });
  useEffect(() => {
    listProjects().then((r) => { setProjects(r.projects); setProject(r.projects[0]?.key || ''); }).catch(() => {});
  }, []);
  const load = async () => {
    setState({ phase: 'loading' });
    try {
      const r = await loadSample(project);
      onLoaded?.(r.accounts);
      setState({ phase: 'done', tickets: r.tickets });
    } catch (e) {
      setState({ phase: 'error', error: e.message });
    }
  };

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Sample project">See TestNinja work end to end before pointing it at your own app.</SectionHead>
      <Card className="flex flex-col gap-5 rounded-[18px] p-6">
        <div className="flex flex-wrap items-start gap-5">
          <NinjaMark size={64} />
          <div className="min-w-[260px] flex-1">
            <h3 className="m-0 text-[17px] font-bold leading-6">Ninja Tasks demo app</h3>
            <p className="m-0 mt-0.5 text-fg-2">Adds the demo app’s test account and four work items, each built to show a different result: one passes, one has a seeded bug, one is held back by a feature flag, and an AI help assistant has two. Open one and press Run test.</p>
          </div>
        </div>
        <div className="grid gap-3 @2xl:grid-cols-3">
          {TICKETS.map(([title, tone, verdict]) => (
            <div key={title} className="flex flex-col gap-2 rounded-[14px] border border-line p-4">
              <span className="flex items-center gap-2 text-xs font-bold"><StatusMark tone={tone} size={16} /><span className={{ success: 'text-success-text', danger: 'text-danger-text', warning: 'text-warning-text' }[tone]}>{verdict}</span></span>
              <span className="font-medium">{title}</span>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-5">
          <span className="mr-auto text-[13px] text-muted">Pick the Jira project the work items go in.</span>
          {projects.length > 0 && (
            <Select className="w-[220px]" aria-label="Project" value={project} onValueChange={setProject}
              options={projects.map((p) => ({ value: p.key, label: p.name, hint: p.key }))} />
          )}
          <Button variant="primary" disabled={!project} loading={state.phase === 'loading'} onClick={load}>
            {state.phase !== 'loading' && <Plus aria-hidden="true" />}{state.phase === 'done' ? 'Add again' : 'Add sample project'}
          </Button>
        </div>
        {state.phase === 'done' && (
          <ul className="m-0 flex list-none flex-col divide-y divide-line rounded-[14px] border border-line p-0">
            {state.tickets.map((t) => (
              <li key={t.key} className="flex items-center gap-3 px-4 py-2.5">
                <StatusMark tone="success" size={16} />
                <a href={`/browse/${t.key}`} onClick={(e) => openLink(e, `/browse/${t.key}`)} className="font-mono text-[13px] font-medium">{t.key}</a>
                <span className="min-w-0 flex-1 truncate">{t.summary}</span>
                {!t.new && <span className="text-xs text-muted">already existed</span>}
                <Button variant="subtle" size="sm" onClick={(e) => openLink(e, `/browse/${t.key}`)}>Open<ArrowUpRight aria-hidden="true" /></Button>
              </li>
            ))}
          </ul>
        )}
        {state.phase === 'error' && <Message tone="danger" title="Could not add the sample">{state.error}</Message>}
      </Card>
    </div>
  );
}
