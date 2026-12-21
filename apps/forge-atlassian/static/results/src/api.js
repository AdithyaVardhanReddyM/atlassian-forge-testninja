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
// The TestNinja tab in the work item's Activity section: runs, reviews, notes, bugs and shares.
export const getActivity = async (issueKey) => (DEV ? (await mock).mockActivity() : call('/forge/jira/activity', { issueKey }));
// The TestNinja card on a Bitbucket pull request (the Bitbucket app): state, review, test again.
// Add a work item's results to a Confluence page (the run menu in the panel).
export const findPages = async (issueKey, query) => (DEV ? { suggested: [{ id: '98305', title: 'KAN: test report', why: 'TestNinja report page' }, { id: '98306', title: 'Task priorities: product spec', why: 'Linked from the work item' }], found: query ? [{ id: '98307', title: `Release 2.4 checklist`, space: 'Software development' }] : [] } : call('/forge/jira/confluence/pages', { issueKey, query }));
export const addToPage = async (issueKey, pageId, runId) => (DEV ? { url: 'https://example.atlassian.net/wiki/spaces/SD/pages/98307', title: 'Release 2.4 checklist' } : call('/forge/jira/confluence/add', { issueKey, pageId, runId }));
// Chat notifications (settings): Slack, Microsoft Teams and Google Chat incoming webhooks.
export const getChatHooks = async () => (DEV ? (await mock).mockChatHooks() : call('/forge/settings/notifications', {}));
export const saveChatHook = async (hook) => (DEV ? (await mock).mockChatHooks(hook) : call('/forge/settings/notifications/save', hook));
export const deleteChatHook = async (id) => (DEV ? (await mock).mockChatHooks(null, id) : call('/forge/settings/notifications/delete', { id }));
export const testChatHook = async (id) => (DEV ? { ...(await mock).mockChatHooks(), sent: true } : call('/forge/settings/notifications/test', { id }));
export const getPullRequestCard = async (target) => (DEV ? (await mock).mockPrCard() : call('/forge/bitbucket/card', target));
export const cardReview = async (body) => (DEV ? (await mock).mockPrCard(body.decision) : call('/forge/bitbucket/card/review', body));
export const cardRerun = async (body) => (DEV ? { ...(await mock).mockPrCard('rerun'), reply: 'Testing commit 9f2c1ab again on a phone.' } : call('/forge/bitbucket/card/rerun', body));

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

// ---------------------------------------------------------------- phase 5: one criterion
// Comments, "this result is wrong", accepting a known issue, standing checks, bugs, fix prompts.
export const addCriterionNote = async (runId, position, kind, body) => (DEV ? { notes: [{ position, kind, body, at: new Date().toISOString() }] } : call('/forge/jira/criteria/note', { runId, position, kind, body }));
export const acceptKnownIssue = async (runId, position, reason) => (DEV ? { ok: true } : call('/forge/jira/criteria/accept', { runId, position, reason }));
export const addStandingCheck = async (runId, position) => (DEV ? { ok: true, project: 'KAN' } : call('/forge/jira/standing-checks/add', { runId, position }));
export const bugDraft = async (runId, position) => (DEV ? (await mock).mockBugDraft() : call('/forge/jira/bugs/draft', { runId, position }));
export const createBug = async (runId, position, summary, issueTypeId) => (DEV ? { key: 'KAN-41', url: '#' } : call('/forge/jira/bugs/create', { runId, position, summary, issueTypeId }));
export const fixPrompt = async (runId, position) => (DEV ? { prompt: 'Fix this failing acceptance check…', codingAgent: '@claude', canHandOff: true } : call('/forge/jira/fix-prompt', { runId, position }));
export const handOff = async (runId, position) => (DEV ? { ok: true, agent: '@claude' } : call('/forge/jira/handoff', { runId, position }));

// Sharing and exports. A share link's address is shown once, when it is made.
export const createShare = async (issueKey, runId, days) => (DEV ? { url: 'https://testninja.example/share/tns_demo', links: [] } : call('/forge/jira/share/create', { issueKey, runId, days }));
export const listShares = async (issueKey) => (DEV ? { links: [] } : call('/forge/jira/share/list', { issueKey }));
export const revokeShare = async (issueKey, id) => (DEV ? { links: [] } : call('/forge/jira/share/revoke', { issueKey, id }));
export const exportRun = async (runId, format) => (DEV ? { url: '#' } : call('/forge/jira/export', { runId, format }));

// Many work items: bulk runs from a search, sprint or backlog; dashboards and the TestNinja page.
export const bulkPreview = async (req) => (DEV ? (await mock).mockBulk() : call('/forge/jira/bulk/preview', req));
export const bulkStart = async (req) => (DEV ? { keys: ['KAN-2', 'KAN-3'] } : call('/forge/jira/bulk/start', req));
export const bulkStatus = async (keys) => (DEV ? { states: {} } : call('/forge/jira/bulk/status', { keys }));
export const getDashboard = async (kind, opts = {}) => (DEV ? (await mock).mockDashboard(kind) : call('/forge/jira/dashboard', { kind, ...opts }));

// Settings: review rules, presets, standing checks, Confluence.
export const getRules = async () => (DEV ? (await mock).mockRules() : call('/forge/settings/rules', {}));
export const saveRules = async (rules) => (DEV ? { ...(await mock).mockRules(), ...rules } : call('/forge/settings/rules/save', rules));
export const searchGroups = async (query) => (DEV ? { groups: [{ id: 'g1', name: 'qa-team' }, { id: 'g2', name: 'product' }] } : call('/forge/settings/groups', { query }));
// AI checks (aichecks.py): plans, runs and the message limits.
export const aiState = async (issueKey) => (DEV ? (await mock).mockAiState() : call('/forge/jira/ai/state', { issueKey }));
export const aiPlan = async (body) => (DEV ? (await mock).mockAiPlan(body) : call('/forge/jira/ai/plan', body));
export const aiSave = async (plan) => (DEV ? (await mock).mockAiSave(plan) : call('/forge/jira/ai/save', plan));
export const aiDelete = async (id) => (DEV ? { plans: [] } : call('/forge/jira/ai/delete', { id }));
export const aiRun = async (id, messages, places) => (DEV ? (await mock).mockAiRun() : call('/forge/jira/ai/run', { id, messages, places: places || null }));
export const aiRunGet = async (runId) => (DEV ? (await mock).mockAiRun() : call('/forge/jira/ai/run/get', { runId }));
export const getAiSettings = async () => (DEV ? (await mock).mockAiLimits() : call('/forge/settings/ai', {}));
export const saveAiSettings = async (s) => (DEV ? (await mock).mockAiLimits(s) : call('/forge/settings/ai/save', s));
export const getModelSettings = async () => (DEV ? (await mock).mockModel() : call('/forge/settings/model', {}));
export const saveModelSettings = async (s) => (DEV ? (await mock).mockModel(s) : call('/forge/settings/model/save', s));
export const listPlaces = async () => (DEV ? (await mock).mockPlaces() : call('/forge/jira/places', {}));
export const savePlace = async (place) => (DEV ? (await mock).mockPlaces(place) : call('/forge/jira/places/save', place));
export const deletePlace = async (id) => (DEV ? (await mock).mockPlaces(null, id) : call('/forge/jira/places/delete', { id }));
export const listPresets = async () => (DEV ? (await mock).mockPresets() : call('/forge/settings/presets/list', {}));
export const savePreset = async (preset) => (DEV ? (await mock).mockPresets() : call('/forge/settings/presets/save', preset));
export const deletePreset = async (id) => (DEV ? (await mock).mockPresets() : call('/forge/settings/presets/delete', { id }));
export const listStandingChecks = async () => (DEV ? { checks: [{ id: 's1', project: 'KAN', criterion: 'Signing in lands on the task list', from: 'KAN-1', createdAt: new Date().toISOString() }] } : call('/forge/settings/standing-checks/list', {}));
export const removeStandingCheck = async (id) => (DEV ? { checks: [] } : call('/forge/settings/standing-checks/remove', { id }));
export const getConfluence = async () => (DEV ? (await mock).mockConfluence() : call('/forge/settings/confluence', {}));
export const saveConfluence = async (s) => (DEV ? (await mock).mockConfluence(s) : call('/forge/settings/confluence/save', s));
export const createGuide = async () => (DEV ? (await mock).mockConfluence({ guide: true }) : call('/forge/settings/confluence/guide/create', {}));
export const setGuide = async (pageId) => (DEV ? (await mock).mockConfluence() : call('/forge/settings/confluence/guide/set', { pageId }));
export const searchPages = async (query) => (DEV ? { pages: [{ id: '1', title: 'How we test', space: 'Engineering' }] } : call('/forge/settings/confluence/pages', { query }));

// Confluence modules: the byline, the results macro, checking a sentence on the app.
export const pageStatus = async (pageId) => (DEV ? (await mock).mockPageStatus() : call('/forge/confluence/page-status', { pageId }));
export const macroData = async (mode, value) => (DEV ? (await mock).mockMacro() : call('/forge/confluence/macro', { mode, value }));
export const checkOptions = async () => (DEV ? { default: 'https://staging.ninja-tasks.app', recent: [], accounts: [] } : call('/forge/confluence/check/options', {}));
export const startCheck = async (payload) => (DEV ? { run: (await mock).mockState().latestRun } : call('/forge/confluence/check', payload));
export const getCheck = async (runId) => (DEV ? (await mock).mockRun(runId) : call('/forge/confluence/check/get', { runId }));
export const listChecks = async (pageId) => (DEV ? { checks: [] } : call('/forge/confluence/check/list', { pageId }));

// Mobile apps: app builds for the phones, and the site's default devices. A build uploaded here
// goes from the browser straight to Cloud Storage through a short-lived signed link; the backend
// then reads the app's id, name and version from the file.
export const listBuilds = async (issueKey) => (DEV ? (await mock).mockBuilds() : call('/forge/jira/builds', { issueKey }));
export const linkBuild = async (issueKey, platform, url, appId) => (DEV ? (await mock).mockLinkBuild(platform, url) : call('/forge/jira/builds/link', { issueKey, platform, url, appId }));
export async function uploadBuild(issueKey, file, onProgress) {
  if (DEV) return (await mock).mockUploadBuild(file, onProgress);
  const made = await call('/forge/jira/builds/upload', { issueKey, fileName: file.name, size: file.size });
  await new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', made.uploadUrl);
    xhr.setRequestHeader('Content-Type', made.contentType);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total); };
    xhr.onload = () => (xhr.status < 300 ? resolve() : reject(new Error(`The upload failed (${xhr.status}).`)));
    xhr.onerror = () => reject(new Error('The upload failed. Check your connection and try again.'));
    xhr.send(file);
  });
  return call('/forge/jira/builds/complete', { buildId: made.buildId });
}
export const getMobileSettings = async () => (DEV ? (await mock).mockMobile() : call('/forge/settings/mobile/get', {}));
export const saveMobileSettings = async (settings) => (DEV ? (await mock).mockMobile(settings) : call('/forge/settings/mobile/save', settings));
export const deleteBuild = async (buildId) => (DEV ? (await mock).mockMobile(null, buildId) : call('/forge/settings/mobile/delete-build', { buildId }));

// ---------------------------------------------------------------- watching a run live, its logs
// New steps since `after`, and where to watch the screen (a page TestNinja serves, framed in the
// panel). One request of the network log with its headers and bodies, loaded when opened.
export const getLive = async (runId, after = 0) => (DEV ? (await mock).mockLive(after) : call('/forge/jira/runs/live', { runId, after }));
export const getRequest = async (runId, index) => (DEV ? (await mock).mockRequest(index) : call('/forge/jira/runs/request', { runId, index }));

// ---------------------------------------------------------------- test suites
export const listSuites = async (projectKey) => (DEV ? (await mock).mockSuites() : call('/forge/suites/list', { projectKey }));
export const getSuite = async (suiteId) => (DEV ? (await mock).mockSuite(suiteId) : call('/forge/suites/get', { suiteId }));
export const saveSuite = async (suite) => (DEV ? (await mock).mockSuite('new', suite) : call('/forge/suites/save', suite));
export const deleteSuite = async (suiteId) => (DEV ? { ok: true } : call('/forge/suites/delete', { suiteId }));
export const exploreSuite = async (suiteId, steering) => (DEV ? (await mock).mockSuite(suiteId) : call('/forge/suites/explore', { suiteId, steering }));
export const saveSuiteTest = async (test) => (DEV ? (await mock).mockSuite(test.suiteId) : call('/forge/suites/tests/save', test));
export const reviewSuiteTests = async (suiteId, testIds, decision) => (DEV ? (await mock).mockReview2(suiteId, testIds, decision) : call('/forge/suites/tests/review', { suiteId, testIds, decision }));
export const runSuite = async (payload) => (DEV ? { run: (await mock).mockState().latestRun } : call('/forge/suites/run', payload));
export const searchSources = async (query) => (DEV ? (await mock).mockSources(query) : call('/forge/suites/sources/search', { query }));
export const suiteFromPageOptions = async (pageId) => (DEV ? { title: 'Checkout: product spec', address: 'https://staging.ninja-tasks.app', accounts: [{ id: 'a1', label: 'QA user', isDefault: true }], suites: [], jiraUrl: '#' } : call('/forge/confluence/suite-options', { pageId }));

// ---------------------------------------------------------------- visual changes, accessibility,
// failure analysis and the quality report (the KaneAI round)
// A person's call on a page's visual change; a Jira bug for an accessibility issue.
export const reviewPage = async (pageId, decision, note) => (DEV ? (await mock).mockReviewPage(pageId, decision, note) : call('/forge/jira/pages/review', { pageId, decision, note }));
export const a11yDraft = async (pageId, ruleId) => (DEV ? { summary: 'Accessibility: Buttons must have discernible text on Ninja Tasks', issueTypes: [{ id: '10004', name: 'Bug' }, { id: '10001', name: 'Task' }], existing: [] } : call('/forge/jira/a11y/draft', { pageId, ruleId }));
export const a11yBug = async (pageId, ruleId, summary, issueTypeId) => (DEV ? { key: 'KAN-42', url: '#' } : call('/forge/jira/a11y/bug', { pageId, ruleId, summary, issueTypeId }));
// Why a check failed: work it out again, or say whether it helped.
export const refreshAnalysis = async (runId, position) => (DEV ? { analysis: (await mock).mockAnalysis() } : call('/forge/jira/analysis/refresh', { runId, position }));
export const getAnalysis = async (runId, position, since) => (DEV ? { analysis: (await mock).mockAnalysis() } : call('/forge/jira/analysis/get', { runId, position, since }));
export const analysisFeedback = async (runId, position, helpful) => (DEV ? { ok: true } : call('/forge/jira/analysis/feedback', { runId, position, helpful }));
// The quality report (TestNinja page, gadget), the same in Confluence, and its Confluence page.
export const getQuality = async (project, days) => (DEV ? (await mock).mockQuality(days) : call('/forge/jira/quality', { project: project || null, days }));
export const getQualityInConfluence = async (project, days) => (DEV ? (await mock).mockQuality(days) : call('/forge/confluence/quality', { project: project || null, days }));
export const publishQuality = async (project, days) => (DEV ? { url: '#', title: 'TestNinja quality report: KAN' } : call('/forge/jira/quality/publish', { project: project || null, days }));
// Settings: visual and accessibility checks.
export const getChecks = async () => (DEV ? (await mock).mockChecks() : call('/forge/settings/checks', {}));
export const saveChecks = async (s) => (DEV ? (await mock).mockChecks(s) : call('/forge/settings/checks/save', s));

// The coverage map (TestNinja page): screens, controls and gaps per app, worked out from every
// run's own steps; covering gaps (exploring into a suite), a Jira work item, a Confluence page.
export const getCoverage = async (app, days, project) => (DEV ? (await mock).mockCoverage(app, days) : call('/forge/coverage/map', { app: app || null, days, project: project || null }));
export const coverGaps = async (payload) => (DEV ? { suiteId: 's1', runId: 'run-explore', gaps: payload.gaps.length } : call('/forge/coverage/cover', payload));
export const coverageTask = async (payload) => (DEV ? { key: 'KAN-12', url: '#' } : call('/forge/coverage/task', payload));
export const publishCoverage = async (app, days, project) => (DEV ? { url: '#', title: 'Test coverage: shop' } : call('/forge/coverage/publish', { app, days, project: project || null }));

// The app map: explorations, screens, problems (appmap.py); designs from Figma (design.py); the
// same screen across platforms (platforms.py).
const mapMock = DEV ? import('./mock-map.js') : null;
export const getMapOptions = async (app) => (DEV ? (await mapMock).mockMapOptions(app) : call('/forge/map/options', { app: app || null }));
export const startExploration = async (payload) => (DEV ? (await mapMock).mockStartExploration(payload) : call('/forge/map/explore', payload));
export const listExplorations = async (app) => (DEV ? (await mapMock).mockExplorations(app) : call('/forge/map/explorations', { app: app || null }));
export const getExploration = async (id) => (DEV ? (await mapMock).mockExploration(id) : call('/forge/map/exploration', { id }));
export const stopExploration = async (id) => (DEV ? (await mapMock).mockStopExploration(id) : call('/forge/map/exploration/stop', { id }));
export const getScreen = async (app, path) => (DEV ? (await mapMock).mockScreen(app, path) : call('/forge/map/screen', { app, path }));
export const listProblems = async (app, state = 'open') => (DEV ? (await mapMock).mockProblems(app, state) : call('/forge/map/problems', { app, state }));
export const updateProblem = async (id, state, note) => (DEV ? (await mapMock).mockUpdateProblem(id, state) : call('/forge/map/problem/update', { id, state, note: note || null }));
export const problemPrompt = async (id) => (DEV ? (await mapMock).mockPrompt(id) : call('/forge/map/problem/prompt', { id }));
export const problemBug = async (id, projectKey, summary) => (DEV ? { key: 'KAN-31', url: '#' } : call('/forge/map/problem/bug', { id, projectKey, summary: summary || null }));
export const linkDesign = async (app, path, url) => (DEV ? (await mapMock).mockLinkDesign(app, path, url) : call('/forge/map/design/link', { app, path, url }));
export const unlinkDesign = async (app, path) => (DEV ? { design: null } : call('/forge/map/design/unlink', { app, path }));
export const checkDesignNow = async (app, path) => (DEV ? { runId: 'run-design' } : call('/forge/map/design/check', { app, path }));
export const reviewDesign = async (checkId, decision, note) => (DEV ? (await mapMock).mockReviewDesign(checkId, decision, note) : call('/forge/jira/design/review', { checkId, decision, note: note || null }));
export const markPlatformExpected = async (checkId, n, expected) => (DEV ? (await mapMock).mockMarkExpected(checkId, n, expected) : call('/forge/jira/platforms/expected', { checkId, n, expected }));
export const getDesignSettings = async () => (DEV ? (await mapMock).mockDesignSettings() : call('/forge/settings/design', {}));
export const saveDesignSettings = async (s) => (DEV ? (await mapMock).mockDesignSettings(s) : call('/forge/settings/design/save', s));
export const connectFigma = async (token) => (DEV ? (await mapMock).mockDesignSettings({ figma: { connected: true, user: 'design@ninja-tasks.app' } }) : call('/forge/settings/design/figma', { token }));
export const disconnectFigma = async () => (DEV ? (await mapMock).mockDesignSettings({ figma: { connected: false, user: null } }) : call('/forge/settings/design/figma/remove', {}));

// ---------------------------------------------------------------- ideas from the 2025 winners
// Questions TestNinja asks when it is stuck (questions.py): answer, dismiss, draft, ask.
export const answerQuestion = async (questionId, payload) => (DEV ? { ok: true, said: 'Testing 4 acceptance criteria of KAN-9 on the preview.' } : call('/forge/jira/questions/answer', { questionId, ...payload }));
export const dismissQuestion = async (questionId) => (DEV ? { ok: true } : call('/forge/jira/questions/dismiss', { questionId }));
export const draftCriteria = async (issueKey) => (DEV ? { criteria: ['Adding a task with a priority shows the priority as a coloured label on the task.', 'Sorting by priority puts High tasks first.', 'A task without a priority shows no label.'] } : call('/forge/jira/questions/draft', { issueKey }));
export const askForCriteria = async (issueKey, criteria) => (DEV ? { question: (await mock).mockQuestion?.() } : call('/forge/jira/questions/ask', { issueKey, criteria }));
// Checks for a person (personchecks.py).
export const handToPerson = async (runId, position, assignee) => (DEV ? { ok: true } : call('/forge/jira/person-checks/hand', { runId, position, assignee: assignee || null }));
export const checkedByHand = async (runId, position, outcome, note) => (DEV ? { ok: true } : call('/forge/jira/person-checks/done', { runId, position, outcome, note }));
export const releasePersonCheck = async (issueKey, criterion) => (DEV ? { ok: true } : call('/forge/jira/person-checks/release', { issueKey, criterion }));
export const searchUsers = async (issueKey, query) => (DEV ? { users: [{ accountId: 'u1', name: 'Riley Chen' }, { accountId: 'u2', name: 'Sam Patel' }] } : call('/forge/jira/users/search', { issueKey, query }));
// Spec pages that no longer match the app (specdrift.py).
export const checkSpecPages = async (runId) => (DEV ? { started: true } : call('/forge/jira/spec/check', { runId }));
export const dismissSpecFinding = async (id) => (DEV ? { ok: true } : call('/forge/jira/spec/dismiss', { id }));
export const commentOnSentence = async (pageId, sentence, runId) => (DEV ? { ok: true, commentUrl: 'https://example.atlassian.net/wiki' } : call('/forge/confluence/check/comment', { pageId, sentence, runId }));
// Customer reports from Jira Service Management (customers.py).
export const planCustomerReport = async (issueKey) => (DEV ? (await mock).mockCustomerPlan?.() : call('/forge/jira/customer/plan', { issueKey }));
export const reproduceCustomerReport = async (payload) => (DEV ? (await mock).mockCustomerRun?.() : call('/forge/jira/customer/reproduce', payload));
export const customerProjects = async () => (DEV ? { projects: [{ key: 'KAN', name: 'First' }], default: 'KAN' } : call('/forge/jira/customer/projects', {}));
export const fileCustomerBug = async (issueKey, projectKey, summary) => (DEV ? { bugKey: 'KAN-12', url: '#' } : call('/forge/jira/customer/bug', { issueKey, projectKey, summary }));
export const replyToCustomer = async (issueKey, text) => (DEV ? { report: null } : call('/forge/jira/customer/reply', { issueKey, text }));
export const setLiveAddress = async (address) => (DEV ? { address } : call('/forge/settings/live-address', { address }));
// The TestNinja page: For you, the approvals log, the welcome.
export const getForYou = async (project) => (DEV ? (await mock).mockForYou?.() : call('/forge/jira/for-you', { project: project || null }));
export const getAudit = async (query) => (DEV ? (await mock).mockAudit?.() : call('/forge/jira/audit', query));
export const auditExport = async (query) => (DEV ? { url: '#' } : call('/forge/jira/audit/export', query));
export const getWelcome = async () => (DEV ? { show: true, bitbucket: false, github: false, hasRuns: false } : call('/forge/jira/welcome', {}));
export const welcomeDone = async () => (DEV ? { show: false } : call('/forge/jira/welcome/done', {}));
