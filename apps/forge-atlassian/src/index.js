// The lozenge beside "TestNinja" in a work item's details column (jira:issueContext
// dynamicProperties). It reads the issue property the TestNinja service writes after every run,
// approval and push (backend workitems.py), so it costs no call to the service and shows what
// JQL and the workflow rule see.
import api, { route } from '@forge/api';

const lozenge = (label, type) => ({ status: { type: 'lozenge', value: { label, type } } });

export function statusOf(p) {
  if (!p || !p.status || p.status === 'Not tested') return lozenge('Not tested', 'default');
  if (p.status === 'Testing') return lozenge('Testing', 'inprogress');
  if (p.status === 'Failed') return lozenge(`${p.failed || 1} failed`, 'removed');
  if (p.status === 'Not verified') return lozenge('Not verified', 'moved');
  if (p.approval === 'Changes requested') return lozenge('Changes requested', 'removed');
  if (p.approval === 'Approved') return lozenge('Approved', 'success');
  if (p.approval === 'Merged') return lozenge('Merged', 'success');
  const score = p.total ? ` ${p.passed}/${p.total}` : '';
  return lozenge(`Passed${score}`, 'success');
}

export async function contextStatus(payload) {
  const key = payload?.extension?.issue?.key || payload?.extension?.issue?.id;
  if (!key) return lozenge('Not tested', 'default');
  try {
    const res = await api.asApp().requestJira(route`/rest/api/3/issue/${key}/properties/testninja`);
    if (res.status === 404) return lozenge('Not tested', 'default');
    if (!res.ok) return {};
    const body = await res.json();
    return statusOf(body?.value);
  } catch {
    return {};
  }
}
