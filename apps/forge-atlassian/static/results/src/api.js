// Calls to the TestNinja backend through Forge Remote. Forge attaches a signed invocation
// token (and the app's Jira token) to every call, so the backend knows the site and user.
import { invokeRemote } from '@forge/bridge';

async function call(path, body) {
  const res = await invokeRemote({ path, method: 'POST', body });
  if (res.status >= 200 && res.status < 300) return res.body;
  const detail = res.body?.detail;
  const message = (typeof detail === 'object' && detail?.error) || detail
    || res.body?.error || `TestNinja service answered ${res.status}`;
  const err = new Error(typeof message === 'string' ? message : JSON.stringify(message));
  err.status = res.status;
  throw err;
}

export const getIssueState = (issueKey) => call('/forge/jira/issue-state', { issueKey });
export const startRun = (payload) => call('/forge/jira/runs', payload);
export const getRun = (runId) => call('/forge/jira/runs/get', { runId });
export const cancelRun = (runId) => call('/forge/jira/runs/cancel', { runId });
