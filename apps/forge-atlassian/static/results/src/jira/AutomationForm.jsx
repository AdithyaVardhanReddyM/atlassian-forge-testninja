// The settings form of TestNinja's Jira Automation actions (the `action` modules' config view):
//   testninja-run-action     Run TestNinja: work item key, optional preset, only failed checks
//   testninja-result-action  Get TestNinja result: work item key
// Fields accept smart values such as {{issue.key}}. Every change is handed to Automation with
// view.submit, so the rule's own Save button keeps what is shown.
import React, { useEffect, useState } from 'react';
import { view } from '@forge/bridge';
import { Field, Input, Switch } from '@/components/ui/controls';

export default function AutomationForm({ moduleKey, context }) {
  const run = moduleKey.endsWith('run-action');
  const initial = context?.extension?.data?.inputs || context?.extension?.data || {};
  const [inputs, setInputs] = useState({ issueKey: '{{issue.key}}', ...(run ? { preset: '', onlyFailed: false, previewUrl: '' } : {}), ...initial });
  const invalid = new Set((context?.extension?.errors?.invalidInputs || []).map((e) => e.name || e));

  useEffect(() => { view.submit(inputs).catch(() => {}); }, [inputs]);
  const set = (k) => (e) => setInputs((v) => ({ ...v, [k]: e?.target ? e.target.value : e }));

  return (
    <div className="flex flex-col gap-4 bg-surface p-4 text-fg">
      <p className="m-0 text-[13px] text-fg-2">
        {run ? 'Starts a TestNinja run on the work item’s pull request preview. The rule goes on at once; use “Get TestNinja result” later to read the outcome.'
          : 'Reads the work item’s latest TestNinja result for later steps of the rule: status, approval, failed, passed, total, summary and gate (pass or block). Pick them from the smart value list.'}
      </p>
      <Field label="Work item key" error={invalid.has('issueKey') ? 'Give a work item key or a smart value.' : undefined}>
        <Input mono value={inputs.issueKey} onChange={set('issueKey')} />
      </Field>
      {run && (
        <>
          <Field label="Preset" optional hint="A run preset’s name from TestNinja settings, such as Dark mode.">
            <Input value={inputs.preset} onChange={set('preset')} />
          </Field>
          <Field label="Preview address" optional hint="Leave empty to use the pull request’s preview.">
            <Input mono value={inputs.previewUrl} onChange={set('previewUrl')} placeholder="https://" />
          </Field>
          <label className="flex items-center gap-3 text-sm">
            <Switch checked={Boolean(inputs.onlyFailed)} onCheckedChange={(v) => setInputs((x) => ({ ...x, onlyFailed: v }))} />
            Only re-test what failed last time
          </label>
        </>
      )}
    </div>
  );
}
