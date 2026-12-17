// The settings form of TestNinja's Jira Automation actions (the `action` modules' config view):
//   testninja-run-action           Run TestNinja: work item key, preset, address, screens, only failed
//   testninja-result-action        Get TestNinja result: work item key
//   testninja-suite-run-action     Run a TestNinja test suite: suite, address, groups, screens
//   testninja-suite-result-action  Get TestNinja test suite result: suite
// Fields accept smart values such as {{issue.key}}. Every change is handed to Automation with
// view.submit, so the rule's own Save button keeps what is shown.
import React, { useEffect, useState } from 'react';
import { view } from '@forge/bridge';
import { Field, Input, Switch } from '@/components/ui/controls';

const KINDS = {
  run: {
    defaults: { issueKey: '{{issue.key}}', preset: '', onlyFailed: false, previewUrl: '', screens: '' },
    intro: 'Starts a TestNinja run on the work item’s pull request preview. The rule goes on at once; use “Get TestNinja result” later to read the outcome.',
  },
  result: {
    defaults: { issueKey: '{{issue.key}}' },
    intro: 'Reads the work item’s latest TestNinja result for later steps of the rule: status, approval, failed, passed, total, summary and gate (pass or block). Pick them from the smart value list.',
  },
  suiteRun: {
    defaults: { suite: '', address: '', groups: '', screens: '' },
    intro: 'Runs a test suite’s kept tests, on its own address or another one, such as a release’s staging site. The rule goes on at once; use “Get TestNinja test suite result” later to read the outcome.',
  },
  suiteResult: {
    defaults: { suite: '' },
    intro: 'Reads a test suite’s latest run for later steps of the rule: status, passed, failed, not verified, total, summary and run id.',
  },
};
const kindOf = (moduleKey = '') => (moduleKey.includes('suite-run-action') ? 'suiteRun'
  : moduleKey.includes('suite-result-action') ? 'suiteResult'
    : moduleKey.includes('result-action') ? 'result' : 'run');

export default function AutomationForm({ moduleKey, context }) {
  const kind = kindOf(moduleKey);
  const initial = context?.extension?.data?.inputs || context?.extension?.data || {};
  const [inputs, setInputs] = useState({ ...KINDS[kind].defaults, ...initial });
  const invalid = new Set((context?.extension?.errors?.invalidInputs || []).map((e) => e.name || e));

  useEffect(() => { view.submit(inputs).catch(() => {}); }, [inputs]);
  const set = (k) => (e) => setInputs((v) => ({ ...v, [k]: e?.target ? e.target.value : e }));

  return (
    <div className="flex flex-col gap-4 bg-surface p-4 text-fg">
      <p className="m-0 text-[13px] text-fg-2">{KINDS[kind].intro}</p>
      {(kind === 'run' || kind === 'result') && (
        <Field label="Work item key" error={invalid.has('issueKey') ? 'Give a work item key or a smart value.' : undefined}>
          <Input mono value={inputs.issueKey} onChange={set('issueKey')} />
        </Field>
      )}
      {kind === 'run' && (
        <>
          <Field label="Preset" optional hint="A run preset’s name from TestNinja settings, such as Dark mode.">
            <Input value={inputs.preset} onChange={set('preset')} />
          </Field>
          <Field label="Preview address" optional hint="Leave empty to use the pull request’s preview.">
            <Input mono value={inputs.previewUrl} onChange={set('previewUrl')} placeholder="https://" />
          </Field>
          <Field label="Screens and devices" optional hint="Such as “desktop and phone”, “every browser”, or “android and ios” for the app build on cloud phones.">
            <Input value={inputs.screens} onChange={set('screens')} placeholder="desktop and phone" />
          </Field>
          <label className="flex items-center gap-3 text-sm">
            <Switch checked={Boolean(inputs.onlyFailed)} onCheckedChange={(v) => setInputs((x) => ({ ...x, onlyFailed: v }))} />
            Only re-test what failed last time
          </label>
        </>
      )}
      {(kind === 'suiteRun' || kind === 'suiteResult') && (
        <Field label="Test suite" hint="The suite’s name as it shows on the TestNinja page, such as Checkout." error={invalid.has('suite') ? 'Give a test suite’s name.' : undefined}>
          <Input value={inputs.suite} onChange={set('suite')} placeholder="Checkout" />
        </Field>
      )}
      {kind === 'suiteRun' && (
        <>
          <Field label="Address" optional hint="Leave empty to use the suite’s own address. Smart values work, such as a version’s staging address.">
            <Input mono value={inputs.address} onChange={set('address')} placeholder="https://" />
          </Field>
          <Field label="Groups" optional hint="Only these groups of tests, separated by commas.">
            <Input value={inputs.groups} onChange={set('groups')} placeholder="Sign-in, Cart" />
          </Field>
          <Field label="Screens and browsers" optional hint="Such as “desktop and phone” or “every browser”. Leave empty for the suite’s own choice.">
            <Input value={inputs.screens} onChange={set('screens')} placeholder="desktop and phone" />
          </Field>
        </>
      )}
    </div>
  );
}
