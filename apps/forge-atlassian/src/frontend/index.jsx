import React, { useEffect, useState } from 'react';
import ForgeReconciler, {
  Heading, Inline, Lozenge, SectionMessage, Spinner, Stack, Text,
} from '@forge/react';
import { invokeRemote, view } from '@forge/bridge';

const App = () => {
  const [state, setState] = useState({ loading: true });

  useEffect(() => {
    (async () => {
      try {
        const context = await view.getContext();
        const issueKey = context?.extension?.issue?.key;
        const res = await invokeRemote({
          path: '/forge/jira/issue-panel',
          method: 'POST',
          body: { issueKey },
        });
        if (res.status !== 200) throw new Error(`Backend answered ${res.status}`);
        setState({ loading: false, data: res.body });
      } catch (err) {
        setState({ loading: false, error: err?.message || String(err) });
      }
    })();
  }, []);

  if (state.loading) return <Spinner label="Connecting to TestNinja" />;
  if (state.error) {
    return (
      <SectionMessage appearance="error" title="TestNinja could not reach its service">
        <Text>{state.error}</Text>
      </SectionMessage>
    );
  }
  const { data } = state;
  return (
    <Stack space="space.100">
      <Inline space="space.100" alignBlock="center">
        <Heading as="h4">Test results</Heading>
        <Lozenge appearance="new">Not tested</Lozenge>
      </Inline>
      <Text>No test run yet for {data.issueKey}. Runs will appear here.</Text>
      <Inline space="space.100">
        <Lozenge appearance="success">Service connected</Lozenge>
        <Text>Backend {data.backendVersion}, {data.environment.toLowerCase()} environment</Text>
      </Inline>
    </Stack>
  );
};

ForgeReconciler.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
