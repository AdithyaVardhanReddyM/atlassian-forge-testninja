// Calls to the TestNinja backend through Forge Remote. Forge attaches a signed invocation
// token (and the app's Jira token) to every call, so the backend knows the site and user.
import { invokeRemote } from '@forge/bridge';

// In `npm run dev` (a plain browser, no Jira) answer from fixtures instead.
const DEV = import.meta.env.DEV;
const mock = DEV ? import('./mock.js') : null;

async function call(path, body) {
  const res = await invokeRemote({ path, method: 'POST', body });
  if (res.status >= 200 && res.status < 300) return res.body;
  if (res.status >= 500 && !res.body?.detail) {
    const err = new Error('The TestNinja service had a problem. Try again in a moment.');
    err.status = res.status;
    throw err;
  }
  const detail = res.body?.detail;
  const message = (typeof detail === 'object' && detail?.error) || detail
    || res.body?.error || `TestNinja service answered ${res.status}`;
  const err = new Error(typeof message === 'string' ? message : JSON.stringify(message));
  err.status = res.status;
  // A next step the backend suggests, such as 'github_sign_in' before approving on GitHub.
  if (typeof detail === 'object' && detail?.action) err.action = detail.action;
  throw err;
}

export const getIssueState = async (issueKey) => (DEV ? (await mock).mockState() : call('/forge/jira/issue-state', { issueKey }));
export const startRun = async (payload) => (DEV ? { run: (await mock).mockState().latestRun } : call('/forge/jira/runs', payload));
export const getRun = async (runId) => (DEV ? (await mock).mockRun(runId) : call('/forge/jira/runs/get', { runId }));
export const cancelRun = async (runId) => (DEV ? {} : call('/forge/jira/runs/cancel', { runId }));

// Test accounts (settings page). Passwords are write-only: they go in, never come back.
export const listAccounts = async () => (DEV ? (await mock).mockAccounts() : call('/forge/settings/accounts/list', {}));
export const saveAccount = async (account) => (DEV ? (await mock).mockAccounts() : call('/forge/settings/accounts/save', account));
export const deleteAccount = async (id) => (DEV ? (await mock).mockAccounts() : call('/forge/settings/accounts/delete', { id }));
export const checkAccount = async (id, previewUrl) => (DEV ? (await mock).mockAccounts(true) : call('/forge/settings/accounts/check', { id, previewUrl }));
export const listProjects = async () => (DEV ? { projects: [{ key: 'KAN', name: 'First' }, { key: 'WEB', name: 'Website' }] } : call('/forge/settings/projects', {}));
export const loadSample = async (projectKey) => (DEV ? { tickets: [{ key: 'KAN-2', summary: 'Add tasks with a priority', new: true }, { key: 'KAN-3', summary: 'Search tasks by title', new: true }, { key: 'KAN-4', summary: 'Bulk-archive completed tasks', new: true }], ...(await mock).mockAccounts() } : call('/forge/settings/sample/load', { projectKey }));

// Pull requests: approve or request changes for the current commit; link Bitbucket workspaces.
export const reviewPullRequest = async (pullRequestId, decision, reason) => (DEV ? (await mock).mockReview(decision, reason) : call('/forge/jira/review', { pullRequestId, decision, reason }));
export const listWorkspaces = async () => (DEV ? (await mock).mockWorkspaces() : call('/forge/settings/bitbucket/list', {}));
export const linkWorkspace = async (installationId, link) => (DEV ? (await mock).mockWorkspaces(true) : call('/forge/settings/bitbucket/link', { installationId, link }));
// Let pull request authors approve their own commits (off by default).
export const setSelfApproval = async (allow) => (DEV ? (await mock).mockWorkspaces(true, allow) : call('/forge/settings/bitbucket/self-approval', { allow }));
export const setPrMedia = async (value) => (DEV ? { ...(await mock).mockWorkspaces(true), prMedia: value } : call('/forge/settings/pr-media', { value }));

// GitHub (settings page): connecting installs the TestNinja GitHub App through GitHub, which sends
// the admin back to the backend; the page then sees the new installation on its next read.
export const getGitHub = async () => (DEV ? (await mock).mockGitHub() : call('/forge/settings/github/get', {}));
export const connectGitHub = async () => (DEV ? { url: 'https://github.com/apps/testninja/installations/new' } : call('/forge/settings/github/connect', {}));
export const disconnectGitHub = async (installationId) => (DEV ? (await mock).mockGitHub(false) : call('/forge/settings/github/disconnect', { installationId }));
// Approvers of GitHub pull requests sign in with GitHub once, so TestNinja knows who wrote what.
export const githubSignIn = async () => (DEV ? { url: 'https://github.com/login/oauth/authorize' } : call('/forge/jira/github/sign-in', {}));

// Vercel (settings page): the token goes in once and never comes back; the page only learns the
// account name. Used to find a commit's preview when Bitbucket's build status links to Vercel's
// dashboard instead of the preview.
export const getVercel = async () => (DEV ? (await mock).mockVercel() : call('/forge/settings/vercel/get', {}));
export const connectVercel = async (token) => (DEV ? (await mock).mockVercel(true) : call('/forge/settings/vercel/connect', { token }));
export const disconnectVercel = async () => (DEV ? (await mock).mockVercel(false) : call('/forge/settings/vercel/disconnect', {}));

// Previews (settings page): where TestNinja finds each pull request's running app, and how the
// browser gets in. Secrets (access entries, the pipeline key) go in and never come back; the key
// is shown once, in the answer to createReportKey.
export const getPreviews = async () => (DEV ? (await mock).mockPreviews() : call('/forge/settings/previews/get', {}));
export const saveAddresses = async (addresses) => (DEV ? (await mock).mockPreviews({ addresses }) : call('/forge/settings/previews/addresses', { addresses }));
export const saveRule = async (rule) => (DEV ? (await mock).mockPreviews({ rule }) : call('/forge/settings/previews/rules/save', rule));
export const deleteRule = async (id) => (DEV ? (await mock).mockPreviews() : call('/forge/settings/previews/rules/delete', { id }));
export const saveAccess = async (entry) => (DEV ? (await mock).mockPreviews({ access: entry }) : call('/forge/settings/previews/access/save', entry));
export const deleteAccess = async (id) => (DEV ? (await mock).mockPreviews() : call('/forge/settings/previews/access/delete', { id }));
export const createReportKey = async () => (DEV ? { ...(await mock).mockPreviews({ key: true }), newKey: 'tnk_demo0000000000000000000000000000000abcd' } : call('/forge/settings/previews/key', {}));
export const checkPreviews = async () => (DEV ? (await mock).mockCheck() : call('/forge/settings/previews/check', {}));

// The last 14 days on this site (settings page header): runs per day by verdict, work items,
// first-run passes and the typical run time.
export const getOverview = async () => (DEV ? (await mock).mockOverview() : call('/forge/settings/overview', {}));

// Agent (settings page): statuses that start a run, screens for runs the agent starts, and keys
// for coding agents (MCP). A key is shown once, in the answer to createAgentKey.
export const getAgentSettings = async () => (DEV ? (await mock).mockAgent() : call('/forge/settings/agent', {}));
export const saveAgentSettings = async (settings) => (DEV ? (await mock).mockAgent(settings) : call('/forge/settings/agent/save', settings));
export const createAgentKey = async (label) => (DEV ? { ...(await mock).mockAgent({ key: label }), newKey: 'tnk_demo0000000000000000000000000000000wxyz' } : call('/forge/settings/agent/keys/create', { label }));
export const revokeAgentKey = async (id) => (DEV ? (await mock).mockAgent() : call('/forge/settings/agent/keys/revoke', { id }));
