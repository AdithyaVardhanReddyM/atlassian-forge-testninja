// Calls to the TestNinja backend through Forge Remote. Forge attaches a signed invocation
// token (and the app's Jira token) to every call, so the backend knows the site and user.
import { invokeRemote } from '@forge/bridge';

// In `npm run dev` (a plain browser, no Jira) answer from fixtures instead.
const DEV = import.meta.env.DEV;
const mock = DEV ? import('./mock.js') : null;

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

export const getIssueState = async (issueKey) => (DEV ? (await mock).mockState() : call('/forge/jira/issue-state', { issueKey }));
export const startRun = async (payload) => (DEV ? { run: (await mock).mockState().latestRun } : call('/forge/jira/runs', payload));
export const getRun = async (runId) => (DEV ? (await mock).mockRun(runId) : call('/forge/jira/runs/get', { runId }));
export const cancelRun = async (runId) => (DEV ? {} : call('/forge/jira/runs/cancel', { runId }));
