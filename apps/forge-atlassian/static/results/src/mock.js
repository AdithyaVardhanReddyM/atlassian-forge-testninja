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
  if (mode === 'rich') return mockRich();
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

// ?mock=rich: a pull request run with the blast radius, API checks, other browsers and full logs.
const IMPACT = {"pr": {"number": 482, "title": "Promo codes at checkout", "repo": "acme/shop", "commit": "abc1234", "host": "github"}, "nodes": [{"id": "pr", "kind": "pr", "label": "#482", "hit": true, "x": 281.1, "y": 164.4}, {"id": "a0", "kind": "area", "label": "Checkout", "why": "", "hit": true, "x": 246.8, "y": 218.6}, {"id": "a1", "kind": "area", "label": "Payments", "why": "", "hit": true, "x": 238.9, "y": 113.8}, {"id": "a2", "kind": "area", "label": "Auth", "why": "", "hit": true, "x": 357.5, "y": 160.8}, {"id": "f0", "kind": "file", "label": "Cart.tsx", "path": "src/checkout/Cart.tsx", "added": 40, "removed": 3, "hit": true, "x": 268.0, "y": 182.5}, {"id": "f1", "kind": "file", "label": "promo.ts", "path": "src/checkout/promo.ts", "added": 22, "removed": 0, "hit": true, "x": 258.9, "y": 187.1}, {"id": "f2", "kind": "file", "label": "stripe.ts", "path": "src/payments/stripe.ts", "added": 5, "removed": 5, "hit": true, "x": 249.5, "y": 135.3}, {"id": "f3", "kind": "file", "label": "api.ts", "path": "src/lib/api.ts", "added": 2, "removed": 1, "hit": true, "x": 309.2, "y": 161.4}, {"id": "f4", "kind": "file", "label": "README.md", "path": "README.md", "added": 4, "removed": 0, "hit": false, "x": 294.4, "y": 142.9}, {"id": "c1", "kind": "test", "label": "Promo code AUTUMN10 takes 10% off", "picked": true, "criterion": 1, "hit": true, "x": 261.1, "y": 252.8}, {"id": "c2", "kind": "test", "label": "Invalid codes show an error", "picked": true, "criterion": 2, "hit": true, "x": 243.0, "y": 264.4}, {"id": "c3", "kind": "test", "label": "Total updates without reload", "picked": true, "criterion": 3, "hit": true, "x": 227.0, "y": 249.9}, {"id": "t1", "kind": "test", "label": "Payments test 1", "code": "T1", "ref": "id1", "suite": "Shop regression", "group": "Payments", "picked": true, "hit": true, "why": null, "x": 208.1, "y": 93.2}, {"id": "t2", "kind": "test", "label": "Auth test 2", "code": "T2", "ref": "id2", "suite": "Shop regression", "group": "Auth", "picked": true, "hit": true, "why": null, "x": 394.5, "y": 159.0}, {"id": "t3", "kind": "test", "label": "Orders test 3", "code": "T3", "ref": "id3", "suite": "Shop regression", "group": "Orders", "picked": false, "hit": false, "why": null, "x": 154.4, "y": 249.8}, {"id": "g0", "kind": "group", "label": "Orders", "hit": false, "x": 145.2, "y": 225.9}, {"id": "t4", "kind": "test", "label": "Search test 4", "code": "T4", "ref": "id4", "suite": "Shop regression", "group": "Search", "picked": false, "hit": false, "why": null, "x": 125.8, "y": 138.0}, {"id": "g1", "kind": "group", "label": "Search", "hit": false, "x": 135.5, "y": 114.4}, {"id": "t5", "kind": "test", "label": "Profile test 5", "code": "T5", "ref": "id5", "suite": "Shop regression", "group": "Profile", "picked": false, "hit": false, "why": null, "x": 245.8, "y": 53.6}, {"id": "g2", "kind": "group", "label": "Profile", "hit": false, "x": 271.4, "y": 52.9}, {"id": "t6", "kind": "test", "label": "Checkout test 6", "code": "T6", "ref": "id6", "suite": "Shop regression", "group": "Checkout", "picked": true, "hit": true, "why": null, "x": 207.1, "y": 241.8}, {"id": "t7", "kind": "test", "label": "Payments test 7", "code": "T7", "ref": "id7", "suite": "Shop regression", "group": "Payments", "picked": true, "hit": true, "why": null, "x": 220.6, "y": 71.6}, {"id": "t8", "kind": "test", "label": "Auth test 8", "code": "T8", "ref": "id8", "suite": "Shop regression", "group": "Auth", "picked": false, "hit": false, "why": null, "x": 410.8, "y": 78.1}, {"id": "g3", "kind": "group", "label": "Auth", "hit": false, "x": 416.9, "y": 102.9}, {"id": "t9", "kind": "test", "label": "Orders test 9", "code": "T9", "ref": "id9", "suite": "Shop regression", "group": "Orders", "picked": false, "hit": false, "why": null, "x": 143.0, "y": 260.3}, {"id": "t10", "kind": "test", "label": "Search test 10", "code": "T10", "ref": "id10", "suite": "Shop regression", "group": "Search", "picked": false, "hit": false, "why": null, "x": 110.3, "y": 137.9}, {"id": "t11", "kind": "test", "label": "Profile test 11", "code": "T11", "ref": "id11", "suite": "Shop regression", "group": "Profile", "picked": false, "hit": false, "why": null, "x": 239.7, "y": 39.4}, {"id": "t12", "kind": "test", "label": "Checkout test 12", "code": "T12", "ref": "id12", "suite": "Shop regression", "group": "Checkout", "picked": true, "hit": true, "why": null, "x": 209.8, "y": 220.4}, {"id": "t13", "kind": "test", "label": "Payments test 13", "code": "T13", "ref": "id13", "suite": "Shop regression", "group": "Payments", "picked": false, "hit": false, "why": null, "x": 443.6, "y": 195.3}, {"id": "g4", "kind": "group", "label": "Payments", "hit": false, "x": 426.6, "y": 214.4}, {"id": "t14", "kind": "test", "label": "Auth test 14", "code": "T14", "ref": "id14", "suite": "Shop regression", "group": "Auth", "picked": false, "hit": false, "why": null, "x": 424.5, "y": 69.2}, {"id": "t15", "kind": "test", "label": "Orders test 15", "code": "T15", "ref": "id15", "suite": "Shop regression", "group": "Orders", "picked": false, "hit": false, "why": null, "x": 133.0, "y": 248.4}, {"id": "t16", "kind": "test", "label": "Search test 16", "code": "T16", "ref": "id16", "suite": "Shop regression", "group": "Search", "picked": false, "hit": false, "why": null, "x": 111.3, "y": 122.4}, {"id": "t17", "kind": "test", "label": "Profile test 17", "code": "T17", "ref": "id17", "suite": "Shop regression", "group": "Profile", "picked": false, "hit": false, "why": null, "x": 254.3, "y": 34.0}, {"id": "t18", "kind": "test", "label": "Checkout test 18", "code": "T18", "ref": "id18", "suite": "Shop regression", "group": "Checkout", "picked": false, "hit": false, "why": null, "x": 315.1, "y": 283.7}, {"id": "g5", "kind": "group", "label": "Checkout", "hit": false, "x": 290.8, "y": 275.9}, {"id": "t19", "kind": "test", "label": "Payments test 19", "code": "T19", "ref": "id19", "suite": "Shop regression", "group": "Payments", "picked": false, "hit": false, "why": null, "x": 458.7, "y": 201.8}, {"id": "t20", "kind": "test", "label": "Auth test 20", "code": "T20", "ref": "id20", "suite": "Shop regression", "group": "Auth", "picked": false, "hit": false, "why": null, "x": 433.0, "y": 83.1}, {"id": "t21", "kind": "test", "label": "Orders test 21", "code": "T21", "ref": "id21", "suite": "Shop regression", "group": "Orders", "picked": false, "hit": false, "why": null, "x": 117.6, "y": 246.5}, {"id": "t22", "kind": "test", "label": "Search test 22", "code": "T22", "ref": "id22", "suite": "Shop regression", "group": "Search", "picked": false, "hit": false, "why": null, "x": 101.3, "y": 110.5}, {"id": "t23", "kind": "test", "label": "Profile test 23", "code": "T23", "ref": "id23", "suite": "Shop regression", "group": "Profile", "picked": false, "hit": false, "why": null, "x": 261.1, "y": 20.0}, {"id": "t24", "kind": "test", "label": "Checkout test 24", "code": "T24", "ref": "id24", "suite": "Shop regression", "group": "Checkout", "picked": false, "hit": false, "why": null, "x": 315.3, "y": 300.1}, {"id": "t25", "kind": "test", "label": "Payments test 25", "code": "T25", "ref": "id25", "suite": "Shop regression", "group": "Payments", "picked": false, "hit": false, "why": null, "x": 452.1, "y": 216.8}, {"id": "t26", "kind": "test", "label": "Auth test 26", "code": "T26", "ref": "id26", "suite": "Shop regression", "group": "Auth", "picked": false, "hit": false, "why": null, "x": 448.3, "y": 88.7}, {"id": "t27", "kind": "test", "label": "Orders test 27", "code": "T27", "ref": "id27", "suite": "Shop regression", "group": "Orders", "picked": false, "hit": false, "why": null, "x": 120.2, "y": 231.2}, {"id": "t28", "kind": "test", "label": "Search test 28", "code": "T28", "ref": "id28", "suite": "Shop regression", "group": "Search", "picked": false, "hit": false, "why": null, "x": 113.7, "y": 101.1}, {"id": "t29", "kind": "test", "label": "Profile test 29", "code": "T29", "ref": "id29", "suite": "Shop regression", "group": "Profile", "picked": false, "hit": false, "why": null, "x": 274.7, "y": 27.6}, {"id": "t30", "kind": "test", "label": "Checkout test 30", "code": "T30", "ref": "id30", "suite": "Shop regression", "group": "Checkout", "picked": false, "hit": false, "why": null, "x": 298.9, "y": 300.1}, {"id": "t31", "kind": "test", "label": "Payments test 31", "code": "T31", "ref": "id31", "suite": "Shop regression", "group": "Payments", "picked": false, "hit": false, "why": null, "x": 455.7, "y": 232.9}, {"id": "t32", "kind": "test", "label": "Auth test 32", "code": "T32", "ref": "id32", "suite": "Shop regression", "group": "Auth", "picked": false, "hit": false, "why": null, "x": 442.4, "y": 103.8}, {"id": "t33", "kind": "test", "label": "Orders test 33", "code": "T33", "ref": "id33", "suite": "Shop regression", "group": "Orders", "picked": false, "hit": false, "why": null, "x": 111.6, "y": 218.3}, {"id": "t34", "kind": "test", "label": "Search test 34", "code": "T34", "ref": "id34", "suite": "Shop regression", "group": "Search", "picked": false, "hit": false, "why": null, "x": 116.3, "y": 85.8}, {"id": "t35", "kind": "test", "label": "Profile test 35", "code": "T35", "ref": "id35", "suite": "Shop regression", "group": "Profile", "picked": false, "hit": false, "why": null, "x": 289.7, "y": 23.7}, {"id": "t36", "kind": "test", "label": "Checkout test 36", "code": "T36", "ref": "id36", "suite": "Shop regression", "group": "Checkout", "picked": false, "hit": false, "why": null, "x": 285.7, "y": 310.0}, {"id": "t37", "kind": "test", "label": "Payments test 37", "code": "T37", "ref": "id37", "suite": "Shop regression", "group": "Payments", "picked": false, "hit": false, "why": null, "x": 439.7, "y": 236.3}, {"id": "t38", "kind": "test", "label": "Auth test 38", "code": "T38", "ref": "id38", "suite": "Shop regression", "group": "Auth", "picked": false, "hit": false, "why": null, "x": 447.2, "y": 119.4}, {"id": "t39", "kind": "test", "label": "Orders test 39", "code": "T39", "ref": "id39", "suite": "Shop regression", "group": "Orders", "picked": false, "hit": false, "why": null, "x": 125.0, "y": 210.4}, {"id": "t40", "kind": "test", "label": "Search test 40", "code": "T40", "ref": "id40", "suite": "Shop regression", "group": "Search", "picked": false, "hit": false, "why": null, "x": 131.4, "y": 89.2}, {"id": "t41", "kind": "test", "label": "Profile test 41", "code": "T41", "ref": "id41", "suite": "Shop regression", "group": "Profile", "picked": false, "hit": false, "why": null, "x": 292.8, "y": 39.0}, {"id": "t42", "kind": "test", "label": "Checkout test 42", "code": "T42", "ref": "id42", "suite": "Shop regression", "group": "Checkout", "picked": false, "hit": false, "why": null, "x": 276.0, "y": 296.7}, {"id": "t43", "kind": "test", "label": "Payments test 43", "code": "T43", "ref": "id43", "suite": "Shop regression", "group": "Payments", "picked": false, "hit": false, "why": null, "x": 428.9, "y": 248.8}, {"id": "t44", "kind": "test", "label": "Auth test 44", "code": "T44", "ref": "id44", "suite": "Shop regression", "group": "Auth", "picked": false, "hit": false, "why": null, "x": 431.5, "y": 123.8}, {"id": "t45", "kind": "test", "label": "Orders test 45", "code": "T45", "ref": "id45", "suite": "Shop regression", "group": "Orders", "picked": false, "hit": false, "why": null, "x": 129.2, "y": 195.4}, {"id": "t46", "kind": "test", "label": "Search test 46", "code": "T46", "ref": "id46", "suite": "Shop regression", "group": "Search", "picked": false, "hit": false, "why": null, "x": 144.8, "y": 81.2}, {"id": "t47", "kind": "test", "label": "Profile test 47", "code": "T47", "ref": "id47", "suite": "Shop regression", "group": "Profile", "picked": false, "hit": false, "why": null, "x": 305.5, "y": 47.9}, {"id": "t48", "kind": "test", "label": "Checkout test 48", "code": "T48", "ref": "id48", "suite": "Shop regression", "group": "Checkout", "picked": false, "hit": false, "why": null, "x": 260.3, "y": 291.9}], "links": [{"from": "pr", "to": "f0", "hit": true}, {"from": "f0", "to": "a0", "hit": true}, {"from": "pr", "to": "f1", "hit": true}, {"from": "f1", "to": "a0", "hit": true}, {"from": "pr", "to": "f2", "hit": true}, {"from": "f2", "to": "a1", "hit": true}, {"from": "pr", "to": "f3", "hit": true}, {"from": "f3", "to": "a2", "hit": true}, {"from": "pr", "to": "f4", "hit": true}, {"from": "a0", "to": "c1", "hit": true}, {"from": "a0", "to": "c2", "hit": true}, {"from": "a0", "to": "c3", "hit": true}, {"from": "a1", "to": "c3", "hit": true}, {"from": "a1", "to": "t1", "hit": true}, {"from": "a2", "to": "t2", "hit": true}, {"from": "g0", "to": "t3", "hit": false}, {"from": "g1", "to": "t4", "hit": false}, {"from": "g2", "to": "t5", "hit": false}, {"from": "a0", "to": "t6", "hit": true}, {"from": "a1", "to": "t7", "hit": true}, {"from": "g3", "to": "t8", "hit": false}, {"from": "g0", "to": "t9", "hit": false}, {"from": "g1", "to": "t10", "hit": false}, {"from": "g2", "to": "t11", "hit": false}, {"from": "a0", "to": "t12", "hit": true}, {"from": "g4", "to": "t13", "hit": false}, {"from": "g3", "to": "t14", "hit": false}, {"from": "g0", "to": "t15", "hit": false}, {"from": "g1", "to": "t16", "hit": false}, {"from": "g2", "to": "t17", "hit": false}, {"from": "g5", "to": "t18", "hit": false}, {"from": "g4", "to": "t19", "hit": false}, {"from": "g3", "to": "t20", "hit": false}, {"from": "g0", "to": "t21", "hit": false}, {"from": "g1", "to": "t22", "hit": false}, {"from": "g2", "to": "t23", "hit": false}, {"from": "g5", "to": "t24", "hit": false}, {"from": "g4", "to": "t25", "hit": false}, {"from": "g3", "to": "t26", "hit": false}, {"from": "g0", "to": "t27", "hit": false}, {"from": "g1", "to": "t28", "hit": false}, {"from": "g2", "to": "t29", "hit": false}, {"from": "g5", "to": "t30", "hit": false}, {"from": "g4", "to": "t31", "hit": false}, {"from": "g3", "to": "t32", "hit": false}, {"from": "g0", "to": "t33", "hit": false}, {"from": "g1", "to": "t34", "hit": false}, {"from": "g2", "to": "t35", "hit": false}, {"from": "g5", "to": "t36", "hit": false}, {"from": "g4", "to": "t37", "hit": false}, {"from": "g3", "to": "t38", "hit": false}, {"from": "g0", "to": "t39", "hit": false}, {"from": "g1", "to": "t40", "hit": false}, {"from": "g2", "to": "t41", "hit": false}, {"from": "g5", "to": "t42", "hit": false}, {"from": "g4", "to": "t43", "hit": false}, {"from": "g3", "to": "t44", "hit": false}, {"from": "g0", "to": "t45", "hit": false}, {"from": "g1", "to": "t46", "hit": false}, {"from": "g2", "to": "t47", "hit": false}, {"from": "g5", "to": "t48", "hit": false}, {"from": "g0", "to": "g1", "hit": false}, {"from": "g1", "to": "g2", "hit": false}, {"from": "g2", "to": "g3", "hit": false}, {"from": "g3", "to": "g4", "hit": false}, {"from": "g4", "to": "g5", "hit": false}, {"from": "g5", "to": "g0", "hit": false}], "areas": ["Checkout", "Payments", "Auth"], "files": 5, "suiteTests": 48, "pickedSuite": 5, "risk": "medium", "summary": "Touches the cart's promo code and the payment call.", "pickedCount": 8, "id": "imp-1", "imageUrl": "#"};
const apiResult = {
  position: 4, criterion: 'GET /v1/orders/{id} returns the order with 10 units and the promo applied', status: 'failed', attempts: 1, startedAt: 64, judgedAt: 78,
  expected: 'Status **200**, `body.items[0].quantity` is 10 and `body.total` is 351.', observed: 'Status 200, but `body.total` is **390** (the promo was not applied).',
  api: { calls: [{ id: 'R1', source: 'agent', method: 'GET', url: 'https://api.staging.nord.test/v1/orders/NS-48213', status: 200, ms: 162, size: 412,
    requestHeaders: { accept: 'application/json', authorization: '•••' }, responseHeaders: { 'content-type': 'application/json' },
    responseBody: JSON.stringify({ id: 'NS-48213', status: 'processing', items: [{ sku: 'WIDGET-A', quantity: 10, unit_price: 39 }], total: 390, currency: 'EUR' }) },
  { id: 'P3', source: 'page', method: 'POST', url: 'https://api.staging.nord.test/v1/cart/promo', status: 422, ms: null, requestBody: '{"code":"autumn10"}', responseBody: '{"error":"unknown code"}' }],
  checks: [{ call: 'R1', path: 'status', operator: 'equals', expected: '200', actual: '200', passed: true },
    { call: 'R1', path: 'body.items[0].quantity', operator: 'equals', expected: '10', actual: '10', passed: true },
    { call: 'R1', path: 'body.total', operator: 'equals', expected: '351', actual: '390', passed: false }],
  values: [{ name: 'order_id', value: 'NS-48213', from: 'the page' }] },
};
const suiteResult = { position: 5, criterion: 'Promo code takes 10% off the cart total\n   Steps: ...', title: 'Promo code takes 10% off the cart total', group: 'Checkout', testId: 't6',
  status: 'passed', attempts: 1, startedAt: 78, judgedAt: 92, expected: 'Total drops from €390 to €351.', observed: 'The total reads **€351.00** after applying `AUTUMN10`.',
  plannedSteps: ['Open the cart with 10 × Widget A', 'Enter `AUTUMN10`', 'Press **Apply**'] };
const firefoxResult = { ...results[2], position: 6, screen: 'firefox', status: 'passed', startedAt: 3, judgedAt: 21, observed: 'On Firefox the completed todo disappears as expected.' };
const network = [
  { i: 0, at: 0.4, method: 'GET', url: 'https://demo.playwright.dev/todomvc/', status: 200, type: 'document', ms: 84, size: 4120, position: null, screen: 'desktop', api: false, detail: false },
  { i: 1, at: 0.9, method: 'GET', url: 'https://demo.playwright.dev/todomvc/js/bundle.js', status: 200, type: 'script', ms: 4350, size: 243698, position: null, screen: 'desktop', api: false, detail: false },
  { i: 2, at: 12.2, method: 'POST', url: 'https://api.staging.nord.test/v1/cart/promo', status: 422, type: 'fetch', ms: 96, size: 31, position: 3, screen: 'desktop', api: true, detail: true },
  { i: 3, at: 66, method: 'GET', url: 'https://api.staging.nord.test/v1/orders/NS-48213', status: 200, type: 'fetch', ms: 162, size: 412, position: 4, screen: 'desktop', api: true, detail: true },
];
const consoleLog = [
  { level: 'warn', text: 'Warning: Each child in a list should have a unique "key" prop.', position: 1, at: 12, screen: 'desktop' },
  { level: 'error', text: 'Failed to load resource: the server responded with a status of 422 ()', position: 3, at: 40, screen: 'desktop' },
  { level: 'log', text: 'cart updated {items: 1}', position: 1, at: 14, screen: 'desktop' },
];
const vitals = [{ url: 'https://demo.playwright.dev/todomvc/#/', lcp: 920, fcp: 410, cls: 0.02, inp: 180, ttfb: 88, position: 1, screen: 'desktop' },
  { url: 'https://demo.playwright.dev/todomvc/#/cart', lcp: 3100, fcp: 900, cls: 0.18, inp: 260, ttfb: 620, position: 3, screen: 'desktop' }];
const rich = { ...finished, pullRequest: '482', commit: 'abc1234def', trigger: 'pr', screens: ['desktop', 'firefox'],
  results: [...results.map((r) => ({ ...r, screen: 'desktop' })), { ...apiResult, screen: 'desktop' }, { ...suiteResult, screen: 'desktop' }, firefoxResult], impact: IMPACT,
  counts: { passed: 4, failed: 2, could_not_verify: 0, not_tested: 0, overridden: 0, pending: 0 },
  evidence: { ...finished.evidence, network, console: consoleLog, vitals,
    browserRecordings: [{ screen: 'firefox', device: 'Firefox', seconds: 24, url: 'https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.webm' }] } };
export const mockRich = () => ({ ticket, latestRun: rich, history: [older], pullRequests, accountId: 'acct-me', presets, codingAgent: '@claude', standingChecks: [] });

const STEPS = [
  { seq: 1, at: 0.2, kind: 'screen', text: 'Testing on a desktop screen', position: null, screen: 'desktop' },
  { seq: 2, at: 1.1, kind: 'action', text: 'Open https://demo.playwright.dev/todomvc/', position: null, screen: 'desktop' },
  { seq: 3, at: 3.4, kind: 'say', text: 'Adding a todo first, then checking the list.', position: 1, screen: 'desktop' },
  { seq: 4, at: 4.0, kind: 'action', text: 'Type “Buy milk” into textbox “What needs to be done?”', position: 1, screen: 'desktop' },
  { seq: 5, at: 5.2, kind: 'action', text: 'Press Enter', position: 1, screen: 'desktop' },
  { seq: 6, at: 28.8, kind: 'result', text: 'Criterion 1 passed', position: 1, ok: true, screen: 'desktop' },
  { seq: 7, at: 30.1, kind: 'action', text: 'Click checkbox “Toggle Todo”', position: 2, screen: 'desktop' },
  { seq: 8, at: 31.0, kind: 'api', text: 'GET https://api.staging.nord.test/v1/todos', position: 2, screen: 'desktop' },
  { seq: 9, at: 31.4, kind: 'check', text: 'R1 status equals 200', position: 2, ok: true, screen: 'desktop' },
];
export const mockLive = (after) => ({ state: 'running', steps: STEPS.filter((x) => x.seq > after), screens: ['chrome'],
  liveUrl: '#', screenUrl: 'https://placehold.co/1440x990/f4f4f2/6d6e6f?text=Live+view+of+the+browser' });
export const mockRequest = (index) => ({ request: { method: index === 2 ? 'POST' : 'GET', url: network[index]?.url, reqHeaders: { 'content-type': 'application/json', cookie: '•••' },
  reqBody: index === 2 ? '{"code":"autumn10"}' : null, resHeaders: { 'content-type': 'application/json' }, resBody: index === 2 ? '{"error":"unknown code","field":"code"}' : '{"id":"NS-48213","total":390}' } });

// Test suites (the TestNinja page, ?module=testninja-page).
const suiteTests = [
  { id: 't1', position: 1, group: 'Checkout', title: 'Promo code takes 10% off the cart total', kind: 'web', steps: ['Open the cart with 10 × Widget A', 'Enter `AUTUMN10` in **Promo code**', 'Press **Apply**'], expected: 'The total drops from €390.00 to €351.00 and the promo line shows −€39.00.', source: 'Checkout: product spec', priority: 'high', status: 'active', lastStatus: 'passed', lastRunAt: iso(50) },
  { id: 't2', position: 2, group: 'Checkout', title: 'An unknown promo code shows an error', kind: 'web', steps: ['Open the cart', 'Enter `NOPE`', 'Press **Apply**'], expected: 'The message “This code is not valid” appears and the total does not change.', source: 'Checkout: product spec', priority: 'normal', status: 'active', lastStatus: 'failed', lastRunAt: iso(50) },
  { id: 't3', position: 3, group: 'Orders API', title: 'GET an order returns its items and total', kind: 'api', steps: ['GET https://api.staging.nord.test/v1/orders/{{order_id}}'], expected: 'Status 200; body.items[0].quantity is 10; body.total is 351.', source: 'Orders API (OpenAPI)', priority: 'high', status: 'proposed' },
  { id: 't4', position: 4, group: 'Sign in', title: 'Wrong password keeps the user signed out', kind: 'web', steps: ['Open **Sign in**', 'Enter the test email and a wrong password', 'Press **Sign in**'], expected: 'The form says “Email or password is incorrect” and the account menu does not appear.', source: 'explored', priority: 'normal', status: 'proposed' },
];
const suite = { id: 's1', name: 'Checkout', projectKey: 'KAN', goal: 'Promo codes, totals and the order confirmation', targetUrl: 'https://staging.shop.nord.test', testAccountId: 'a1',
  kinds: ['web', 'api'], allowChanges: false, maxTests: 25, onPullRequests: 'affected', schedule: 'weekdays', pageId: '98411', summary: 'Covers promo codes, the cart total and the orders API. Leaves out payment, which needs a real card.',
  sources: [{ kind: 'confluence', id: '98305', title: 'Checkout: product spec' }, { kind: 'jira', key: 'KAN-7', title: 'KAN-7 Checkout epic' }, { kind: 'openapi', url: 'https://api.staging.nord.test/openapi.json', title: 'Orders API' }],
  pages: [{ url: 'https://staging.shop.nord.test/cart', title: 'Cart', text: 'Items, promo code and totals' }, { url: 'https://staging.shop.nord.test/checkout', title: 'Checkout', text: 'Address and payment' }],
  notes: [{ kind: 'mismatch', source: 'Checkout: product spec', says: 'Promo codes are not case-sensitive.', text: '“autumn10” is refused; only “AUTUMN10” works.' },
    { kind: 'unreachable', title: 'Payment', text: 'Needs a real card; left alone.' }],
  counts: { active: 2, proposed: 2, rejected: 0, passed: 1, failed: 1 } };
export const mockSuites = () => ({ suites: new URLSearchParams(window.location.search).get('suites') === 'none' ? [] : [{ ...suite, runState: null },
  { ...suite, id: 's2', name: 'Sign in and accounts', projectKey: null, targetUrl: 'https://staging.shop.nord.test', counts: { active: 6, proposed: 0, rejected: 1, passed: 6, failed: 0 }, runState: 'running' }] });
export const mockSuite = (id, change) => ({ suite: { ...suite, ...(change || {}), id: id === 'new' ? 's1' : id }, tests: suiteTests,
  runs: [{ id: 'r1', purpose: 'suite', state: 'finished', summary: '1 of 2 tests passed, 1 failed.', createdAt: iso(50), trigger: 'schedule' },
    { id: 'r0', purpose: 'explore', state: 'finished', summary: 'Proposed 4 tests for review.', createdAt: iso(70), trigger: 'explore' }],
  exploring: new URLSearchParams(window.location.search).get('exploring') ? { id: 'run-x', state: 'running', live: true } : null });
export const mockReview2 = (id, testIds, decision) => ({ ...mockSuite(id), tests: suiteTests.map((t) => (testIds.includes(t.id) ? { ...t, status: decision } : t)) });
export const mockSources = () => ({ pages: [{ id: '98305', title: 'Checkout: product spec', space: 'Product' }, { id: '98306', title: 'Checkout user flows', space: 'Product' }],
  issues: [{ key: 'KAN-7', summary: 'Checkout epic', type: 'Epic' }] });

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
