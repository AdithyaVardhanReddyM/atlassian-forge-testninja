// The settings forms of TestNinja's Jira Automation actions, in UI Kit so they render inside
// Automation's own panel (the Custom UI form's frame was never given a height there).
// Each action has its own entry file (run.jsx, result.jsx, suite-run.jsx, suite-result.jsx).
import React, { useEffect, useRef, useState } from 'react';
import ForgeReconciler, { Label, HelperMessage, Stack, Text, Textfield, Toggle, Inline, useProductContext } from '@forge/react';
import { events, view } from '@forge/bridge';

const KINDS = {
  run: {
    defaults: { issueKey: '{{issue.key}}', preset: '', previewUrl: '', screens: '', onlyFailed: false },
    intro: 'Starts a TestNinja run on the work item’s pull request preview. The rule goes on at once. TestNinja comments the result on the work item when it finishes; to react in a rule, use an Incoming webhook trigger (TestNinja settings, Notifications).',
    fields: [
      ['issueKey', 'Work item key', 'A key or a smart value, such as {{issue.key}}.'],
      ['preset', 'Preset (optional)', 'A run preset’s name from TestNinja settings, such as Dark mode.'],
      ['previewUrl', 'Preview address (optional)', 'Leave empty to use the pull request’s preview.'],
      ['screens', 'Screens and devices (optional)', 'Such as “desktop and phone” or “every browser”.'],
    ],
    toggle: ['onlyFailed', 'Only re-test what failed last time'],
  },
  result: {
    defaults: { issueKey: '{{issue.key}}' },
    intro: 'Reads the work item’s latest TestNinja result for later steps of the rule: status, approval, failed, passed, total, summary and gate.',
    fields: [['issueKey', 'Work item key', 'A key or a smart value, such as {{issue.key}}.']],
  },
  suiteRun: {
    defaults: { suite: '', address: '', groups: '', screens: '', release: '' },
    intro: 'Runs a test suite’s kept tests, on its own address or another one, such as a release’s staging site. The rule goes on at once; TestNinja posts the result when the run finishes, so no delay step is needed.',
    fields: [
      ['suite', 'Test suite', 'The suite’s name as it shows on the TestNinja page.'],
      ['address', 'Address (optional)', 'Leave empty to use the suite’s own address.'],
      ['groups', 'Groups (optional)', 'Only these groups of tests, separated by commas.'],
      ['screens', 'Screens and browsers (optional)', 'Such as “desktop and phone” or “every browser”.'],
      ['release', 'When it finishes, post to release (optional)', 'Such as {{version.id}}: TestNinja writes the result into the release’s description and adds a Related work link to the recording.'],
    ],
  },
  suiteResult: {
    defaults: { suite: '', release: '' },
    intro: 'Reads a test suite’s latest run, to branch on it in the same rule: status, passed, failed, not verified, total and summary. To act when a run finishes, use an Incoming webhook trigger instead of a delay.',
    fields: [
      ['suite', 'Test suite', 'The suite’s name as it shows on the TestNinja page.'],
      ['release', 'Post to release (optional)', 'A release to write a finished result to, such as {{version.id}}.'],
    ],
  },
};

function Form({ kind }) {
  const spec = KINDS[kind];
  const context = useProductContext();
  const [inputs, setInputs] = useState(null);
  const latest = useRef(null);
  useEffect(() => {
    if (!context || inputs) return;
    const saved = context.extension?.data?.inputs || {};
    const start = { ...spec.defaults, ...saved };
    latest.current = start;
    setInputs(start);
    view.submit(start).catch(() => {});
  }, [context]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const sub = events.on('AUTOMATION_ACTION_SUBMIT', () => { if (latest.current) view.submit(latest.current).catch(() => {}); });
    return () => { sub.then((s) => s.unsubscribe()).catch(() => {}); };
  }, []);
  if (!inputs) return <Text>Loading…</Text>;
  const change = (key, value) => {
    // Fields are uncontrolled: a value round-trip through the host drops keystrokes while typing.
    const next = { ...latest.current, [key]: value };
    latest.current = next;
    if (typeof value === 'boolean') setInputs(next);
    view.submit(next).catch(() => {});
  };
  return (
    <Stack space="space.200">
      <Text>{spec.intro}</Text>
      {spec.fields.map(([key, label, hint]) => (
        <Stack key={key} space="space.050">
          <Label labelFor={`tn-${key}`}>{label}</Label>
          <Textfield id={`tn-${key}`} defaultValue={inputs[key] || ''} onChange={(e) => change(key, e.target.value)} />
          <HelperMessage>{hint}</HelperMessage>
        </Stack>
      ))}
      {spec.toggle && (
        <Inline space="space.100" alignBlock="center">
          <Toggle id={`tn-${spec.toggle[0]}`} isChecked={Boolean(inputs[spec.toggle[0]])}
            onChange={(e) => change(spec.toggle[0], Boolean(e.target.checked))} />
          <Label labelFor={`tn-${spec.toggle[0]}`}>{spec.toggle[1]}</Label>
        </Inline>
      )}
    </Stack>
  );
}

export function mount(kind) {
  ForgeReconciler.render(<React.StrictMode><Form kind={kind} /></React.StrictMode>);
}
