// Development-only fixtures so the panel can be designed in a normal browser (npm run dev).
// Never bundled in production builds: api.js imports this only when import.meta.env.DEV.
const ticket = {
  id: '10001', key: 'KAN-1', summary: 'Todo list: add and complete todos', type: 'Story',
  criteria: [
    'A user can add a todo by typing it in the input and pressing Enter; it appears in the list.',
    'Marking a todo as complete lowers the "items left" counter by one.',
    'A completed todo is removed from the list automatically right after it is checked.',
  ],
  source: 'section', previewUrl: 'https://demo.playwright.dev/todomvc/', outOfScope: ['Editing a todo in place'],
  loomLinks: [], guessed: false,
};
const iso = (minsAgo) => new Date(Date.now() - minsAgo * 60000).toISOString();
const results = [
  { position: 1, criterion: ticket.criteria[0], status: 'passed', attempts: 1, startedAt: 0, judgedAt: 29,
    expected: 'Typing **Buy milk** into the `.new-todo` input and pressing Enter adds it to the list.',
    observed: 'Typed "Buy milk", pressed Enter. The list now shows one item, "Buy milk", and the counter reads "1 item left".',
    screenshotUrl: 'https://placehold.co/1440x900/f4f5f7/172b4d?text=TodoMVC+%E2%80%94+Buy+milk' },
  { position: 2, criterion: ticket.criteria[1], status: 'passed', attempts: 1, startedAt: 29, judgedAt: 39,
    expected: 'Checking the todo changes the counter from `1 item left` to `0 items left`.',
    observed: 'Clicked the **Toggle Todo** checkbox. Counter changed from "1 item left" to "0 items left".' },
  { position: 3, criterion: ticket.criteria[2], status: 'failed', attempts: 2, startedAt: 39, judgedAt: 64,
    expected: 'After checking its **Toggle Todo** checkbox, the completed todo is removed from the list without clicking *Clear completed*.',
    observed: 'Checked "Buy milk". It stayed visible in `.todo-list`, struck through:\n- `checked=true` on the checkbox\n- counter shows "0 items left"\n- a "Clear completed" button appeared instead',
    screenshotUrl: 'https://placehold.co/1440x900/fff1ec/ae2e24?text=Still+in+the+list' },
];
const finished = {
  id: 'run-2', issueKey: 'KAN-1', state: 'finished', trigger: 'run', viewport: 'desktop',
  previewUrl: ticket.previewUrl, commit: null, error: null,
  summary: '2 of 3 criteria passed, 1 failed.', statusLine: '1 failed, 2 of 3 passed',
  counts: { passed: 2, failed: 1, could_not_verify: 0, not_tested: 0, overridden: 0, pending: 0 },
  createdAt: iso(4), startedAt: iso(4), finishedAt: iso(2.9), model: 'gemini', modelCalls: 14, costUsd: 0.087,
  browserActions: 27, results,
  evidence: {
    recordingUrl: 'https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.webm', recordingSeconds: 65,
    consoleErrors: [{ kind: 'console.error', text: 'Warning: Each child in a list should have a unique "key" prop.' }],
    failedRequests: [], notTested: [{ what: 'Editing a todo in place', why: 'Listed as out of scope on the ticket' }],
    contactSheetUrl: null, agentNotes: null,
  },
};
const running = {
  ...finished, id: 'run-3', state: 'running', summary: 'Testing: 1 of 3 criteria done so far.', statusLine: 'Testing 1/3',
  createdAt: iso(0.6), startedAt: iso(0.6), finishedAt: null, costUsd: 0.02,
  counts: { passed: 1, failed: 0, could_not_verify: 0, not_tested: 0, overridden: 0, pending: 2 },
  results: results.map((r, i) => (i === 0 ? r : { ...r, status: 'pending', expected: null, observed: null, startedAt: null, judgedAt: null })),
  evidence: null,
};
const older = { ...finished, id: 'run-1', createdAt: iso(60 * 5), statusLine: '3 of 3 passed', trigger: 'rerun',
  counts: { passed: 3, failed: 0, could_not_verify: 0, not_tested: 0, overridden: 0, pending: 0 } };

const accounts = [
  { id: 'a1', label: 'Reviewer', loginUrl: 'https://ninja-tasks.vercel.app/', username: 'reviewer@ninjatasks.test', hasPassword: true,
    notes: 'No 2FA on this account.', isDefault: true, lastCheckedAt: iso(12), lastLoginOkAt: iso(12), lastLoginError: null, checking: false },
  { id: 'a2', label: 'Admin', loginUrl: null, username: 'admin@ninjatasks.test', hasPassword: true,
    notes: null, isDefault: false, lastCheckedAt: iso(60 * 26), lastLoginOkAt: null, lastLoginError: 'The page said "That email and password do not match an account."', checking: false },
];
// ?accounts=none shows the empty state, ?accounts=one only the default account.
export const mockAccounts = (checking = false) => {
  const mode = new URLSearchParams(window.location.search).get('accounts');
  const list = mode === 'none' ? [] : mode === 'one' ? accounts.slice(0, 1) : accounts;
  return { accounts: list.map((a, i) => ({ ...a, checking: checking && i === 0 })) };
};
export const isSettingsMock = () => new URLSearchParams(window.location.search).get('mock') === 'settings';

const pullRequests = [{
  id: 'pr-1', host: 'bitbucket', repo: 'acme/ninja-tasks', number: 7, title: 'Make search ignore case',
  branch: 'feature/kan-3-search', commit: 'abc123def4567890', state: 'open', draft: false,
  previewUrl: 'https://ninja-tasks-git-kan-3.vercel.app', authorAccountId: 'acct-author',
  status: 'Awaiting approval', mergeAllowed: false, currentRunId: 'run-2', approval: null,
  url: 'https://bitbucket.org/acme/ninja-tasks/pull-requests/7',
}];
export const mockReview = (decision, reason) => ({ pullRequests: [{ ...pullRequests[0],
  status: decision === 'approved' ? 'Approved for commit abc123d' : 'Changes requested on commit abc123d',
  mergeAllowed: decision === 'approved', approval: { decision, reason, accountId: 'acct-me', at: new Date().toISOString() } }] });
export const mockWorkspaces = (linked = false, allowSelfApproval = false) => ({ workspaces: [
  { installationId: 'bb-1', workspaceUuid: '{4f1c}', name: 'acme', linked, lastSeenAt: iso(3) },
], allowSelfApproval, prMedia: 'private' });

// GitHub: ?github=none shows the empty state, ?github=off a server without the GitHub App.
export const mockGitHub = (linked = true) => {
  const mode = new URLSearchParams(window.location.search).get('github');
  return {
    configured: mode !== 'off',
    installations: linked && !mode ? [{ installationId: '9001', account: 'acme', accountType: 'Organization', repositorySelection: 'selected',
      manageUrl: 'https://github.com/organizations/acme/settings/installations/9001', linkedAt: iso(2), suspended: false }] : [],
    appUrl: 'https://github.com/apps/testninja', myLogin: 'acme-dev',
  };
};

export const mockVercel = (connected = new URLSearchParams(window.location.search).has('vercel')) => (
  connected ? { connected: true, account: 'acme-dev', connectedAt: iso(2) } : { connected: false });

// ------------------------------------------------------------------ mobile apps
// ?mock=mobile: a finished run on both phones; mobile-running while it runs; mobile-ready: a
// work item with app builds and no preview, not tested yet. The videos are dev-only files in
// dev-media/ (git-ignored), from a real run.
const appTicket = {
  ...ticket, key: 'KAN-12', summary: 'Tasks app: swipe to delete and pull to refresh', previewUrl: null,
  criteria: [
    'Swiping a task to the left shows **Delete**, and tapping it removes the task from the list.',
    'Pulling the list down refreshes it and shows "Updated just now".',
    'Long-pressing a task opens a menu with **Edit** and **Duplicate**.',
  ],
};
const builds = [
  { id: 'b-and', platform: 'android', state: 'ready', source: 'pipeline', fileName: 'app-debug.apk', appId: 'com.ninja.tasks', appName: 'Ninja Tasks',
    version: '1.4.0', buildNumber: '41', commit: '9f2c41ab77d1', pullRequest: 12, issueKey: 'KAN-12', createdAt: iso(14) },
  { id: 'b-ios', platform: 'ios', state: 'ready', source: 'pipeline', fileName: 'NinjaTasks.app.zip', appId: 'com.ninja.tasks', appName: 'Ninja Tasks',
    version: '1.4.0', buildNumber: '41', commit: '9f2c41ab77d1', pullRequest: 12, issueKey: 'KAN-12', createdAt: iso(13) },
];
const recentBuilds = [
  { id: 'b-old', platform: 'android', state: 'ready', source: 'upload', fileName: 'app-release.apk', appId: 'com.ninja.tasks', appName: 'Ninja Tasks',
    version: '1.3.2', buildNumber: '38', issueKey: 'KAN-9', createdAt: iso(60 * 30) },
];
const MODELS = { android: ['phone', 'tablet', 'foldable'], ios: ['iphone', 'iphone-se', 'iphone-17e', 'iphone-16-pro-max', 'ipad', 'ipad-pro-13'] };
const OS = { android: ['14', '15', '16', '17'], ios: ['17', '18', '26', '27'] };
let mobileSettings = { devices: { android: { model: 'phone', os: '15' }, ios: { model: 'iphone', os: '26' } }, autoTest: true };
export const mockBuilds = () => ({ builds, recent: recentBuilds, settings: mobileSettings, models: MODELS, osVersions: OS });
export const mockLinkBuild = (platform, url) => ({ build: { id: `b-${Date.now()}`, platform, state: 'ready', source: 'link', fileName: url.split('/').pop(), link: url, createdAt: new Date().toISOString() } });
export async function mockUploadBuild(file, onProgress) {
  for (let i = 1; i <= 10; i += 1) { await new Promise((r) => setTimeout(r, 120)); onProgress?.(i / 10); }
  const platform = file.name.endsWith('.apk') ? 'android' : 'ios';
  return { build: { id: `b-${Date.now()}`, platform, state: 'ready', source: 'upload', fileName: file.name, appId: 'com.ninja.tasks', appName: 'Ninja Tasks', version: '1.5.0', buildNumber: '42', createdAt: new Date().toISOString() } };
}
let mobileBuilds = [...builds, ...recentBuilds];
export const mockMobile = (save, deleteId) => {
  if (save) mobileSettings = { ...mobileSettings, ...save };
  if (deleteId) mobileBuilds = mobileBuilds.filter((b) => b.id !== deleteId);
  return { settings: mobileSettings, builds: mobileBuilds, models: MODELS, osVersions: OS,
    key: { hint: 'x9Qa', createdAt: iso(60 * 24), lastUsedAt: iso(13) }, reportUrl: 'https://testninja.example/report/build' };
};
const phoneResults = [
  { position: 1, criterion: appTicket.criteria[0], status: 'passed', screen: 'android', attempts: 1, startedAt: 2, judgedAt: 31,
    expected: 'Swiping **Buy milk** left reveals **Delete**; tapping it removes the row.', observed: 'Swiped "Buy milk" left, **Delete** appeared, tapped it. The list went from 3 tasks to 2 and "Buy milk" is gone.',
    steps: ['Swipe the task "Buy milk" to the left', 'Tap **Delete**'] },
  { position: 2, criterion: appTicket.criteria[1], status: 'passed', screen: 'android', attempts: 1, startedAt: 31, judgedAt: 58,
    expected: 'Pulling down shows the refresh spinner, then "Updated just now".', observed: 'Pulled the list down; a spinner showed for about a second, then the header read "Updated just now".' },
  { position: 3, criterion: appTicket.criteria[2], status: 'passed', screen: 'android', attempts: 1, startedAt: 58, judgedAt: 96,
    expected: 'A long press on a task opens a menu with **Edit** and **Duplicate**.', observed: 'Long-pressed "Call the bank"; a menu opened with "Edit", "Duplicate" and "Delete".' },
  { position: 4, criterion: appTicket.criteria[0], status: 'failed', screen: 'ios', attempts: 2, startedAt: 1, judgedAt: 14,
    expected: 'Swiping **Buy milk** left reveals **Delete**; tapping it removes the row.',
    observed: 'Swiped "Buy milk" left twice. No **Delete** button appeared:\n- the row moved 8 points and snapped back\n- the list still shows 3 tasks',
    steps: ['Swipe the task "Buy milk" to the left', 'Swipe again, slower'] },
  { position: 5, criterion: appTicket.criteria[1], status: 'passed', screen: 'ios', attempts: 1, startedAt: 14, judgedAt: 23,
    expected: 'Pulling down shows the refresh spinner, then "Updated just now".', observed: 'Pulled down; "Updated just now" appeared under the title.' },
  { position: 6, criterion: appTicket.criteria[2], status: 'passed', screen: 'ios', attempts: 1, startedAt: 23, judgedAt: 33,
    expected: 'A long press on a task opens a menu with **Edit** and **Duplicate**.', observed: 'Long-pressed "Call the bank"; the context menu shows "Edit", "Duplicate" and "Delete".' },
];
const phoneRun = {
  ...finished, id: 'run-m1', issueKey: 'KAN-12', previewUrl: null, viewport: 'android', screens: ['android', 'ios'], commit: '9f2c41ab77d1', pullRequest: '12',
  builds: { android: { id: 'b-and', name: 'Ninja Tasks', appId: 'com.ninja.tasks', version: '1.4.0', buildNumber: '41', commit: '9f2c41ab77d1', source: 'pipeline' },
    ios: { id: 'b-ios', name: 'Ninja Tasks', appId: 'com.ninja.tasks', version: '1.4.0', buildNumber: '41', commit: '9f2c41ab77d1', source: 'pipeline' } },
  devices: { android: { model: 'phone', os: '15' }, ios: { model: 'iphone', os: '26' } },
  summary: '5 of 6 checks passed; swipe to delete fails on iPhone.', statusLine: '1 failed, 5 of 6 passed', browserActions: 41,
  counts: { passed: 5, failed: 1, could_not_verify: 0, not_tested: 0, overridden: 0, pending: 0 },
  results: phoneResults,
  evidence: {
    recordingUrl: null, recordingSeconds: null, consoleErrors: [], failedRequests: [], notTested: [], agentNotes: null,
    deviceRecordings: [
      { screen: 'android', url: '/dev-media/android.mp4', seconds: 111.7, device: 'Android phone, Android 15' },
      { screen: 'ios', url: '/dev-media/ios.mp4', seconds: 33.5, device: 'iPhone 16 Pro, iOS 26' },
    ],
    appProblems: [{ screen: 'ios', kind: 'error', text: '[TaskList] swipe action provider returned no actions for row 0' }],
  },
};

export function mockState() {
  const mode = new URLSearchParams(window.location.search).get('mock') || 'finished';
  if (mode === 'mobile') return { ticket: appTicket, latestRun: phoneRun, history: [older], pullRequests, accountId: 'acct-me', presets, codingAgent: '@claude', standingChecks: [] };
  if (mode === 'mobile-running') {
    const live = { ...phoneRun, state: 'running', finishedAt: null, evidence: null, summary: 'Testing on both phones.', statusLine: 'Testing 3/6',
      counts: { passed: 3, failed: 0, could_not_verify: 0, not_tested: 0, overridden: 0, pending: 3 },
      results: phoneResults.map((r) => ([1, 2, 4].includes(r.position) ? { ...r, status: r.position === 4 ? 'pending' : r.status } : { ...r, status: 'pending', startedAt: null, judgedAt: null })) };
    return { ticket: appTicket, latestRun: live, history: [], accountId: 'acct-me' };
  }
  if (mode === 'mobile-ready') return { ticket: appTicket, latestRun: null, history: [], accounts: [] };
  if (mode === 'ready') return { ticket, latestRun: null, history: [], accounts: accounts.map(({ id, label, username, isDefault, lastLoginOkAt }) => ({ id, label, username, isDefault, lastLoginOkAt })) };
  if (mode === 'running') return { ticket, latestRun: running, history: [finished, older] };
  if (mode === 'blocked') {
    const blocked = { ...finished, summary: 'Nothing could be verified (the preview asks for a login).', statusLine: '0 of 3 passed, 3 unverified',
      counts: { passed: 0, failed: 0, could_not_verify: 3, not_tested: 0, overridden: 0, pending: 0 },
      results: results.map((r) => ({ ...r, status: 'could_not_verify', blocker: 'The preview redirects to `/login`. Add a **test account** in TestNinja settings so the agent can sign in.' })) };
    return { ticket, latestRun: blocked, history: [] };
  }
  // ?mock=main: a re-run asked for in a PR comment whose failure also happens on main.
  if (mode === 'main' || mode === 'main-running') {
    const onMain = {
      ...finished, pullRequest: '1', commit: 'bee30124d743', trigger: 'comment', viewport: 'phone',
      steering: 'on a phone, check the empty state',
      results: results.map((r) => (r.status === 'failed' ? { ...r, mainStatus: mode === 'main' ? 'failed' : null } : r)),
      mainCheck: { state: mode === 'main' ? 'finished' : 'running', branch: 'main', commit: 'eb126d9fb8c0', note: null },
    };
    return { ticket, latestRun: onMain, history: [older], pullRequests, accountId: 'acct-me' };
  }
  return { ticket, latestRun: finished, history: [older], pullRequests, accountId: 'acct-me', presets, codingAgent: '@claude', standingChecks: [] };
}
export const mockRun = (id) => ({ run: { ...older, id } });

// Previews settings: one address, one rule, one access entry; ?previews=empty starts blank.
let previewState = null;
export const mockPreviews = (change = {}) => {
  if (!previewState) {
    const empty = new URLSearchParams(window.location.search).get('previews') === 'empty';
    previewState = empty
      ? { addresses: [], rules: [], access: [], key: null }
      : {
        addresses: ['*.preview.acme.com', 'ninja-tasks-*.vercel.app'],
        rules: [{ id: 'r1', repository: 'acme/ninja-tasks', template: 'https://pr-{pr}.preview.acme.com', versionPath: '/version.json' }],
        access: [{ id: 'a1', addresses: 'ninja-tasks-*.vercel.app', kind: 'vercel', name: null, createdAt: iso(5) }],
        key: { hint: 'x9Qa', createdAt: iso(4), lastUsedAt: iso(1) },
      };
  }
  if (change.addresses) previewState.addresses = change.addresses;
  if (change.rule) previewState.rules = [...previewState.rules, { id: `r${Date.now()}`, ...change.rule }];
  if (change.access) previewState.access = [...previewState.access, { id: `a${Date.now()}`, ...change.access, secret: undefined, createdAt: iso(0) }];
  if (change.key) previewState.key = { hint: 'abcd', createdAt: iso(0), lastUsedAt: null };
  return {
    ...previewState,
    reportUrl: 'https://testninja-backend-958932356400.us-east4.run.app/report/deployment',
    repositories: ['acme/ninja-tasks', 'acme/admin'],
  };
};

export const mockCheck = () => ({ pullRequests: [
  { repo: 'acme/ninja-tasks', number: 7, title: 'Make search ignore case', commit: 'abc123def456',
    preview: 'https://pr-7.preview.acme.com', source: 'pipeline', note: null, reachable: true, problem: null },
  { repo: 'acme/ninja-tasks', number: 9, title: 'Bulk archive', commit: 'fed987cba654',
    preview: 'https://ninja-tasks-git-kan-4-acme.vercel.app', source: 'build_status', note: null, reachable: false,
    problem: 'Vercel asks for a login before the preview loads (Vercel Authentication). Add a Vercel protection bypass secret for this address under **Preview access** in TestNinja settings.' },
  { repo: 'acme/admin', number: 3, title: 'New billing page', commit: '0123456789ab', preview: null, source: null,
    note: '**Pipeline #45** passed on commit `0123456` but did not say where the preview is. Tell TestNinja where it runs under **Previews** in TestNinja settings: add the TestNinja step to the pipeline that deploys it, or an address rule.',
    reachable: null, problem: null },
] });

// Settings overview: 14 days of runs by verdict. ?overview=empty shows a site with no runs yet.
export const mockOverview = () => {
  const empty = new URLSearchParams(window.location.search).get('overview') === 'empty';
  const pattern = [[2, 1, 0], [3, 0, 0], [1, 0, 1], [1, 0, 0], [0, 0, 0], [0, 0, 0], [2, 1, 0],
    [5, 0, 0], [3, 1, 0], [2, 0, 0], [4, 0, 1], [0, 0, 0], [0, 0, 0], [3, 1, 0]];
  const days = pattern.map(([allClear, needsWork, blocked], i) => ({
    date: new Date(Date.now() - (13 - i) * 86400000).toISOString().slice(0, 10),
    allClear: empty ? 0 : allClear, needsWork: empty ? 0 : needsWork, blocked: empty ? 0 : blocked, other: 0,
  }));
  return empty ? { days, runs: 0, workItems: 0, passedFirstTime: null, typicalSeconds: null }
    : { days, runs: 38, workItems: 17, passedFirstTime: 61, typicalSeconds: 108 };
};

// Agent settings (settings page, Agent tab).
let agentState = {
  startStatuses: [{ id: '3', name: 'Ready for testing' }],
  screens: ['desktop', 'phone'],
  statuses: [{ id: '1', name: 'To Do' }, { id: '2', name: 'In Progress' }, { id: '3', name: 'Ready for testing' }, { id: '4', name: 'In Review' }, { id: '5', name: 'Done' }],
  mcpUrl: 'https://testninja-backend.example.run.app/mcp',
  keys: [{ id: 'k1', label: 'Priya’s Claude Code', hint: 'q7Zx', createdAt: new Date(Date.now() - 86400000 * 3).toISOString(), lastUsedAt: new Date(Date.now() - 3600000).toISOString() }],
};
export function mockAgent(change) {
  if (change?.key) agentState = { ...agentState, keys: [...agentState.keys, { id: `k${agentState.keys.length + 1}`, label: change.key, hint: 'wxyz', createdAt: new Date().toISOString(), lastUsedAt: null }] };
  else if (change) agentState = { ...agentState, ...change };
  return agentState;
}

// ---------------------------------------------------------------- phase 5 and Confluence

export const mockBugDraft = () => ({
  project: 'KAN', summary: 'Fails: A completed todo is removed from the list automatically right after it is checked',
  issueTypes: [{ id: '10004', name: 'Bug' }, { id: '10001', name: 'Task' }],
  steps: ['Add the task "Buy milk"', 'Check its **Toggle Todo** box'],
  expected: results[2].expected, observed: results[2].observed,
  existing: [], similar: [{ key: 'KAN-31', summary: 'Completed todos stay in the list', status: 'In Progress', type: 'Bug' }],
});
export const mockBulk = () => ({ limit: 30, items: [
  { key: 'KAN-2', summary: 'Add tasks with a priority', status: 'In Review', type: 'Story', state: 'finished', statusLine: '1 failed, 2 of 3 passed' },
  { key: 'KAN-3', summary: 'Search tasks by title', status: 'In Progress', type: 'Story', state: 'finished', statusLine: '3 of 3 passed' },
  { key: 'KAN-4', summary: 'Bulk-archive completed tasks', status: 'To Do', type: 'Story', state: null },
] });
export const mockDashboard = (kind) => {
  const awaiting = [{ key: 'KAN-3', issueSummary: 'Search tasks by title', pullRequest: 7, repository: 'acme/ninja-tasks', commit: 'abc123d', result: '3 of 3 criteria passed.', waitingSince: iso(140), host: 'bitbucket', url: '#' }];
  const failed = [{ key: 'KAN-2', issueSummary: 'Add tasks with a priority', summary: '2 of 3 criteria passed, 1 failed.', finishedAt: iso(30), failed: [{ number: 2, criterion: 'Priority shows as a coloured flag' }], couldNotVerify: [], scope: 'sprint' }];
  const merged = [{ key: 'KAN-9', issueSummary: 'Dark mode toggle', pullRequest: 12, repository: 'acme/ninja-tasks', reason: 'Merged without approval', mergedAt: iso(60 * 30), url: '#' }];
  const sprints = [
    { id: 1, name: 'KAN Sprint 1', state: 'closed', items: 9, tested: 6, firstRunRate: 50, passRate: 83 },
    { id: 2, name: 'KAN Sprint 2', state: 'closed', items: 11, tested: 9, firstRunRate: 56, passRate: 89 },
    { id: 3, name: 'KAN Sprint 3', state: 'active', items: 8, tested: 5, firstRunRate: 60, passRate: 80 },
  ];
  if (kind === 'page') return { awaiting, failed, merged, recent: [{ key: 'KAN-2', issueSummary: 'Add tasks with a priority', state: 'finished', statusLine: '1 failed, 2 of 3 passed', createdAt: iso(30), trigger: 'pr' }] };
  if (kind === 'passrate') return { sprints };
  return { items: { awaiting, failed, merged }[kind] || [] };
};
export const mockRules = () => ({ approvalsRequired: 1, group: null, allowSelfApproval: false, codingAgent: '@claude',
  knownAgents: [{ value: '@claude', label: 'Claude Code (@claude)' }, { value: '@copilot', label: 'GitHub Copilot coding agent (@copilot)' }] });
let presets = [{ id: 'p1', name: 'Dark mode', colorScheme: 'dark', locale: null, testAccountId: null, screens: [], steering: null },
  { id: 'p2', name: 'French on a phone', colorScheme: null, locale: 'fr-FR', testAccountId: 'a1', screens: ['phone'], steering: null }];
export const mockPresets = () => ({ presets, languages: [{ value: 'fr-FR', label: 'French' }, { value: 'de-DE', label: 'German' }, { value: 'ja-JP', label: 'Japanese' }] });
let confluence = { connected: true, spaceKey: 'ENG', spaceId: '1', reportEpics: true, reportReleases: false, readLinkedPages: true,
  checkAddress: 'https://staging.ninja-tasks.app', guide: null, error: null,
  spaces: [{ id: '1', key: 'ENG', name: 'Engineering' }, { id: '2', key: 'PROD', name: 'Product' }],
  pages: [{ kind: 'epic', ref: 'KAN-5', pageId: '98305', title: 'Test report: Task archive (KAN-5)', updatedAt: iso(20), url: '#', error: null }] };
export const mockConfluence = (change = {}) => {
  if (change.guide) confluence = { ...confluence, guide: { id: '9', title: 'Testing guide', url: '#' } };
  else confluence = { ...confluence, ...change };
  return confluence;
};
export const mockPageStatus = () => ({ page: { id: '98305', title: 'Task archive spec' }, report: null, byline: '2 of 3 passed', site: 'https://example.atlassian.net', items: [
  { key: 'KAN-2', title: 'Add tasks with a priority', status: 'Failed', approval: 'Awaiting approval', failed: 1, passed: 2, total: 3, statusLine: '1 failed, 2 of 3 passed', testedAt: iso(30) },
  { key: 'KAN-3', title: 'Search tasks by title', status: 'Passed', approval: 'Approved', failed: 0, passed: 3, total: 3, statusLine: '3 of 3 passed', testedAt: iso(90) },
  { key: 'KAN-4', title: null, status: 'Not tested', approval: 'No pull request', failed: 0, passed: 0, total: 0, statusLine: null, testedAt: null },
] });
export const mockMacro = () => ({ ...mockPageStatus(), configured: true, run: null });
