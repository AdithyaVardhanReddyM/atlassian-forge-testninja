// Dev fixtures for the app map (`npm run dev`, never in the Forge bundle): a sample task app with
// drawn screens, moves between them, problems explorers found, a Figma frame against the built
// settings page, and the settings screen on iPhone next to Android. Pictures are served by the
// dev server from src/mock-assets/map.
//   ?explore=running   an exploration in progress that moves on every few seconds
//   ?coverage=shop     the older coverage fixture (mock-coverage.json) instead
const img = (name) => `/src/mock-assets/map/${name}.webp`;
const now = Date.now();
const iso = (minutesAgo) => new Date(now - minutesAgo * 60000).toISOString();
const APP = 'bitbucket:opensoftware/ninja-tasks';

const desktop = (name) => ({ url: img(name), width: 1440, height: 900, platform: 'web', device: 'desktop' });
const control = (key, role, name, state, did = [], missing = [], usedBy = []) => ({ key, role, name, kind: role === 'textbox' ? 'field' : role === 'checkbox' ? 'toggle' : role === 'combobox' ? 'choice' : 'action', state, done: did.length, need: state === 'covered' ? did.length : did.length + missing.length, did, missing, usedBy, row: false });

const screens = [
  { path: '/', title: 'Tasks', url: 'https://ninja-tasks.vercel.app/', state: 'visited', area: null, pct: 62, done: 8, need: 13,
    counts: { covered: 5, partial: 2, none: 2, not_measured: 0 },
    controls: [
      control('button|add task', 'button', 'Add task', 'covered', ['Clicked'], [], ['c:KAN-2:a']),
      control('textbox|new task', 'textbox', 'New task', 'partial', ['Filled in'], ['Never sent empty'], ['c:KAN-2:a']),
      control('combobox|priority', 'combobox', 'Priority', 'partial', ['Picked “High”'], ['Only “High” picked'], ['c:KAN-2:b']),
      control('checkbox|show archived', 'checkbox', 'Show archived', 'none', [], ['Never turned on', 'Never turned off']),
      control('button|clear completed', 'button', 'Clear completed', 'none', [], ['Never clicked']),
      control('link|archive', 'link', 'Archive', 'covered', ['Clicked'], [], ['c:KAN-3:a']),
    ],
    tests: ['c:KAN-2:a', 'c:KAN-2:b', 'c:KAN-3:a'], checked: ['c:KAN-2:a', 'c:KAN-2:b'], runs: 4, browsers: ['chrome', 'firefox'], lastVisitedAt: iso(42), bugs: [], failed: 1, changes: 1, shared: 2,
    capture: { url: '/src/mock-assets/page-captured.webp', width: 1440, height: 900, platform: 'web', device: 'desktop' }, platforms: ['web'], devices: ['desktop', 'firefox'],
    problems: { high: 0, medium: 1, low: 0 }, explored: true, platform: 'web' },
  { path: '/sign-in', title: 'Sign in', url: 'https://ninja-tasks.vercel.app/sign-in', state: 'visited', area: null, pct: 100, done: 4, need: 4,
    counts: { covered: 3, partial: 0, none: 0, not_measured: 0 }, controls: [control('button|sign in', 'button', 'Sign in', 'covered', ['Clicked'], [], ['c:KAN-2:a'])],
    tests: ['c:KAN-2:a'], checked: [], runs: 4, browsers: ['chrome'], lastVisitedAt: iso(42), bugs: [], failed: 0, changes: 0, shared: 0,
    capture: desktop('signin'), platforms: ['web'], devices: ['desktop'], explored: true, platform: 'web' },
  { path: '/tasks/:id', title: 'Buy oat milk', url: 'https://ninja-tasks.vercel.app/tasks/42', state: 'visited', area: 'tasks', pct: 40, done: 2, need: 5,
    counts: { covered: 1, partial: 1, none: 2, not_measured: 0 },
    controls: [control('button|save', 'button', 'Save', 'covered', ['Clicked'], [], ['c:KAN-3:a']), control('button|delete task', 'button', 'Delete task', 'none', [], ['Never clicked'])],
    tests: ['c:KAN-3:a'], checked: ['c:KAN-3:a'], runs: 2, browsers: ['chrome'], lastVisitedAt: iso(180), bugs: ['KAN-14'], failed: 1, changes: 0, shared: 2,
    capture: desktop('task'), platforms: ['web'], devices: ['desktop'], problems: { high: 1, medium: 0, low: 0 }, explored: true, platform: 'web' },
  { path: '/archive', title: 'Archive', url: 'https://ninja-tasks.vercel.app/archive', state: 'visited', area: null, pct: 75, done: 3, need: 4,
    counts: { covered: 2, partial: 1, none: 0, not_measured: 0 }, controls: [control('button|restore …', 'button', 'Restore …', 'partial', ['Clicked'], [])],
    tests: ['c:KAN-3:a'], checked: ['c:KAN-3:a'], runs: 2, browsers: ['chrome'], lastVisitedAt: iso(300), bugs: [], failed: 0, changes: 0, shared: 2,
    capture: desktop('archive'), platforms: ['web'], devices: ['desktop'], explored: true, platform: 'web' },
  { path: '/settings', title: 'Settings', url: 'https://ninja-tasks.vercel.app/settings', state: 'unvisited', area: null, pct: null, done: 0, need: 9, controls: [],
    known: true, foundBy: 'explore', parent: '/', linkedFrom: ['/'], controlCount: 7, tests: [], checked: [], runs: 0, bugs: [], changes: 0, lastVisitedAt: null,
    capture: desktop('settings'), platforms: ['android', 'ios', 'web'], devices: ['desktop'], problems: { high: 0, medium: 0, low: 1 },
    design: { name: 'Settings, desktop', state: 'drift', differences: 4 }, compare: { state: 'different', differences: 3, a: 'ios', b: 'android' }, explored: true, platform: 'web' },
  { path: '/settings/billing', title: 'Billing', url: 'https://ninja-tasks.vercel.app/settings/billing', state: 'unvisited', area: null, pct: null, done: 0, need: 6, controls: [],
    known: true, foundBy: 'explore', parent: null, linkedFrom: [], controlCount: 5, tests: [], checked: [], runs: 0, bugs: [], changes: 0, lastVisitedAt: null,
    capture: desktop('billing'), platforms: ['web'], devices: ['desktop'], problems: { high: 1, medium: 0, low: 0 }, explored: true, platform: 'web' },
  { path: '/reports', title: null, url: null, state: 'unvisited', area: null, pct: null, done: 0, need: 0, controls: [],
    known: false, foundBy: null, parent: '/', linkedFrom: ['/'], controlCount: 0, tests: [], checked: [], runs: 0, bugs: [], changes: 0, lastVisitedAt: null, platform: 'web' },
  { path: '/help', title: 'Page not found', url: 'https://ninja-tasks.vercel.app/help', state: 'unvisited', area: null, pct: null, done: 0, need: 0, controls: [],
    known: true, foundBy: 'explore', parent: '/', linkedFrom: ['/'], controlCount: 0, tests: [], checked: [], runs: 0, bugs: [], changes: 0, lastVisitedAt: null,
    capture: desktop('notfound'), platforms: ['web'], devices: ['desktop'], problems: { high: 1, medium: 0, low: 0 }, explored: true, platform: 'web' },
];
const moves = [
  { from: '/sign-in', to: '/', tests: 6, explores: 2, via: [['Sign in', 8]] },
  { from: '/', to: '/tasks/:id', tests: 4, explores: 3, via: [['Buy oat milk', 5], ['Pay the rent', 2]] },
  { from: '/', to: '/archive', tests: 2, explores: 1, via: [['Archive', 3]] },
  { from: '/', to: '/settings', tests: 0, explores: 3, via: [['Settings', 3]] },
  { from: '/settings', to: '/settings/billing', tests: 0, explores: 2, via: [['Payment methods', 2]] },
  { from: '/tasks/:id', to: '/', tests: 3, explores: 1, via: [['Back to tasks', 4]] },
  { from: '/', to: '/help', tests: 0, explores: 1, via: [['Help', 1]] },
  { from: '/archive', to: '/tasks/:id', tests: 0, explores: 1, via: [['Pay the rent', 1]] },
];
const tests = {
  'c:KAN-2:a': { kind: 'criterion', title: 'Adding a task with a priority shows it at the top of the list', key: 'KAN-2', status: 'passed', runId: 'run-1', at: iso(42) },
  'c:KAN-2:b': { kind: 'criterion', title: 'The priority dropdown offers Low, Medium and High', key: 'KAN-2', status: 'failed', runId: 'run-1', at: iso(42) },
  'c:KAN-3:a': { kind: 'criterion', title: 'Searching by title narrows the list as you type', key: 'KAN-3', status: 'passed', runId: 'run-2', at: iso(180) },
};
const gaps = [
  { id: '/::checkbox|show archived', type: 'control', path: '/', key: 'checkbox|show archived', name: 'Show archived', role: 'checkbox', kind: 'toggle', state: 'none', missing: ['Never turned on', 'Never turned off'], score: 9, reasons: ['Changed by 1 pull request'], tests: 3, high: true },
  { id: '/tasks/:id::button|delete task', type: 'control', path: '/tasks/:id', key: 'button|delete task', name: 'Delete task', role: 'button', kind: 'action', state: 'none', missing: ['Never clicked'], score: 8, reasons: ['Key action', '1 bug filed from this screen'], tests: 1, high: true },
  { id: '/settings', type: 'screen', path: '/settings', name: 'Settings', state: 'unvisited', missing: ['No test opened this screen'], score: 7, reasons: ['Found by exploring'], tests: 0, high: false },
  { id: '/settings/billing', type: 'screen', path: '/settings/billing', name: 'Billing', state: 'unvisited', missing: ['No test opened this screen'], score: 7, reasons: ['Found by exploring'], tests: 0, high: false },
  { id: '/::button|clear completed', type: 'control', path: '/', key: 'button|clear completed', name: 'Clear completed', role: 'button', kind: 'action', state: 'none', missing: ['Never clicked'], score: 6, reasons: [], tests: 3, high: false },
  { id: '/reports', type: 'screen', path: '/reports', name: '/reports', state: 'unvisited', missing: ['No test opened this screen'], score: 6, reasons: ['Linked from 1 tested screen'], tests: 0, high: false },
];

let added = 0;           // screens an exploration in progress has added so far (dev only)
export function mockMapData(app, days) {
  const running = new URLSearchParams(window.location.search).get('explore') === 'running';
  const shown = running ? screens.slice(0, Math.min(screens.length, 3 + added)) : screens;
  const paths = new Set(shown.map((s) => s.path));
  return {
    apps: [{ id: APP, label: 'ninja-tasks', host: 'bitbucket', repo: 'opensoftware/ninja-tasks', screens: shown.length, lastRunAt: iso(42) }],
    app: APP, appInfo: { id: APP, label: 'ninja-tasks', host: 'bitbucket', repo: 'opensoftware/ninja-tasks', screens: shown.length, lastRunAt: iso(42) },
    period: { days: Number(days) || 30, from: iso(43200), to: iso(0) }, published: false,
    summary: { pct: 64, previous: 51, done: 17, need: 26, reached: 4, known: shown.length, gaps: gaps.length, high: 2, unchecked: 1, runs: 6, tests: 3, lastRunAt: iso(42),
      problems: { high: 3, medium: 1, low: 1 }, explored: shown.filter((s) => s.explored).length },
    areas: [{ id: 'tasks', label: 'Tasks', pct: 40, screens: ['/tasks/:id'], visited: 1 }],
    screens: shown, moves: moves.filter((m) => paths.has(m.from) && paths.has(m.to)), gaps: gaps.filter((g) => paths.has(g.path)),
    shared: [control('link|tasks', 'link', 'Tasks', 'covered', ['Clicked']), control('link|settings', 'link', 'Settings', 'none', [], ['Never clicked'])],
    tests,
  };
}

// ---------------------------------------------------------------- problems

let problems = [
  { id: 'p1', path: '/help', kind: 'broken_link', kindLabel: 'Broken link', severity: 'high', title: '“Help” leads to a page that does not exist',
    detail: 'From /, “Help” opens /help, which shows “Page not found”.', platform: 'web', device: 'desktop', seen: 3, state: 'open', bugKey: null,
    firstSeenAt: iso(1440), lastSeenAt: iso(12), imageUrl: img('notfound'), evidence: { steps: ['Open https://ninja-tasks.vercel.app/', 'Click link “Help”'] } },
  { id: 'p2', path: '/settings/billing', kind: 'request', kindLabel: 'Failed request', severity: 'high', title: 'GET /api/invoices answered 500',
    detail: '{"error":"invoice service unavailable"}', platform: 'web', device: 'desktop', seen: 2, state: 'open', bugKey: null,
    firstSeenAt: iso(90), lastSeenAt: iso(14), imageUrl: img('billing'), evidence: { url: 'https://ninja-tasks.vercel.app/api/invoices', method: 'GET', status: 500 } },
  { id: 'p3', path: '/tasks/:id', kind: 'behaviour', kindLabel: 'Unexpected behaviour', severity: 'high', title: 'Save does nothing when the title is empty',
    detail: 'Cleared the title of “Buy oat milk” and pressed **Save**: no message appeared, the old title came back after a reload, and the button stayed enabled.',
    platform: 'web', device: 'desktop', seen: 1, state: 'open', bugKey: null, firstSeenAt: iso(16), lastSeenAt: iso(16), imageUrl: img('task'),
    evidence: { steps: ['Click link “Buy oat milk”', 'Type “” into textbox “Title”', 'Click button “Save”', 'Reload the page'] } },
  { id: 'p4', path: '/', kind: 'a11y', kindLabel: 'Accessibility', severity: 'medium', title: 'Buttons must have discernible text',
    detail: '1 element breaks the rule “button-name” (WCAG 4.1.2).', platform: 'web', device: 'desktop', seen: 5, state: 'open', bugKey: null,
    firstSeenAt: iso(4000), lastSeenAt: iso(13), imageUrl: '/src/mock-assets/page-captured.webp',
    evidence: { rule: 'button-name', help: 'Buttons must have discernible text', helpUrl: 'https://dequeuniversity.com/rules/axe/4.12/button-name', elements: ['.toolbar > .icon-only'] } },
  { id: 'p5', path: '/settings', kind: 'visual', kindLabel: 'Looks broken', severity: 'low', title: 'Language shows “En-US” instead of “en-US”',
    detail: 'The language row reads “En-US”; every other place in the app writes language codes in lower case.', platform: 'web', device: 'desktop', seen: 1, state: 'open', bugKey: null,
    firstSeenAt: iso(15), lastSeenAt: iso(15), imageUrl: img('settings'), evidence: {} },
];
export const mockProblems = (_app, state) => ({ problems: problems.filter((p) => state === 'all' || p.state === state) });
export function mockUpdateProblem(id, state) {
  problems = problems.map((p) => (p.id === id ? { ...p, state } : p));
  return { problem: problems.find((p) => p.id === id) };
}
export const mockPrompt = (id) => ({ prompt: `TestNinja's explorer found a problem in ninja-tasks on the screen ${problems.find((p) => p.id === id)?.path}.\n\n${problems.find((p) => p.id === id)?.title}` });

// ---------------------------------------------------------------- designs and platforms

export const DESIGN_CHECKS = [{
  id: 'dc1', runId: 'run-1', path: '/settings', frame: 'Settings, desktop', figmaUrl: 'https://www.figma.com/design/AbC123/Ninja-Tasks?node-id=12-34',
  pageUrl: 'https://ninja-tasks.vercel.app/settings', screen: 'desktop', source: 'work_item', state: 'drift', note: null,
  summary: 'The built page follows the design closely, but the title is smaller, one row sits lower, one label is grey and a language code changed case.',
  designUrl: img('design-settings'), builtUrl: img('built-settings'), width: 1440, height: 900, builtHeight: 900,
  differences: [
    { n: 1, kind: 'size', what: 'The “Settings” title is 30 px; the design has 34 px', severity: 'medium', content: false, design: { x: 76, y: 100, w: 150, h: 48 }, built: { x: 76, y: 100, w: 134, h: 44 } },
    { n: 2, kind: 'spacing', what: 'The gap above “Notifications” is 28 px; the design has 16 px', severity: 'medium', content: false, design: { x: 80, y: 344, w: 1280, h: 68 }, built: { x: 80, y: 356, w: 1280, h: 68 } },
    { n: 3, kind: 'colour', what: '“Appearance” is grey (#787878); the design uses the text colour #1e1f21', severity: 'medium', content: false, design: { x: 106, y: 446, w: 118, h: 30 }, built: { x: 106, y: 458, w: 118, h: 30 } },
    { n: 4, kind: 'wording', what: '“en-US” is written “En-US”', severity: 'medium', content: false, design: { x: 1226, y: 532, w: 72, h: 30 }, built: { x: 1226, y: 544, w: 72, h: 30 } },
    { n: 5, kind: 'content', what: 'The payment method in the design is sample data', severity: 'low', content: true, design: { x: 1180, y: 280, w: 110, h: 30 }, built: { x: 1180, y: 280, w: 110, h: 30 } },
  ],
  counts: { drift: 4, content: 1 }, review: null, createdAt: iso(15),
}];

export const PLATFORM_CHECKS = [{
  id: 'pc1', runId: 'run-1', criterion: 'The settings screen lists notifications, appearance and language', path: '/settings', state: 'different',
  summary: 'The same rows on both, but Notifications is a switch on Android, the order of Appearance and Language differs, and Android has no Privacy & Security row.',
  a: { screen: 'ios', label: 'iPhone 17', position: 3, imageUrl: img('ios-settings'), width: 402, height: 874 },
  b: { screen: 'android', label: 'Pixel 9', position: 7, imageUrl: img('android-settings'), width: 402, height: 874 },
  differences: [
    { n: 1, kind: 'control', what: 'Notifications shows “On” as text on iPhone, a switch on Android', a: { x: 0.04, y: 0.277, w: 0.92, h: 0.064 }, b: { x: 0.04, y: 0.302, w: 0.92, h: 0.082 }, platformNormal: false, expected: false, severity: 'medium' },
    { n: 2, kind: 'order', what: 'Appearance comes before Language on iPhone, after it on Android', a: { x: 0.04, y: 0.341, w: 0.92, h: 0.128 }, b: { x: 0.04, y: 0.384, w: 0.92, h: 0.165 }, platformNormal: false, expected: false, severity: 'low' },
    { n: 3, kind: 'missing', what: '“Privacy & Security” is on iPhone, not on Android', a: { x: 0.04, y: 0.469, w: 0.92, h: 0.064 }, b: null, platformNormal: false, expected: false, severity: 'high' },
    { n: 4, kind: 'content', what: 'Payment methods shows Apple Pay on iPhone, Google Pay on Android', a: { x: 0.04, y: 0.213, w: 0.92, h: 0.064 }, b: { x: 0.04, y: 0.22, w: 0.92, h: 0.082 }, platformNormal: false, expected: true, severity: 'low' },
    { n: 5, kind: 'style', what: 'Large title on iPhone, a back arrow and a smaller title on Android', a: { x: 0.04, y: 0.07, w: 0.5, h: 0.06 }, b: { x: 0.04, y: 0.06, w: 0.5, h: 0.05 }, platformNormal: true, expected: false, severity: 'low' },
  ].map((d) => ({ ...d, kindLabel: d.kind })),
  counts: { real: 3, normal: 1, expected: 1 }, createdAt: iso(15),
}, {
  id: 'pc2', runId: 'run-1', criterion: 'The task list shows each task with its due date', path: '/', state: 'same', summary: 'Both phones show the same tasks with their due dates.',
  a: { screen: 'ios', label: 'iPhone 17', position: 1, imageUrl: img('ios-tasks'), width: 402, height: 874 },
  b: { screen: 'android', label: 'Pixel 9', position: 5, imageUrl: img('android-tasks'), width: 402, height: 874 },
  differences: [], counts: { real: 0, normal: 0, expected: 0 }, createdAt: iso(15),
}];

export function mockReviewDesign(checkId, decision, note) {
  DESIGN_CHECKS.forEach((c) => { if (c.id === checkId) c.review = decision === 'clear' ? null : { decision, note, by: 'acct-me', at: new Date().toISOString() }; });
  return { checks: DESIGN_CHECKS };
}
export function mockMarkExpected(checkId, n, expected) {
  const c = PLATFORM_CHECKS.find((x) => x.id === checkId);
  c.differences = c.differences.map((d) => (d.n === n ? { ...d, expected } : d));
  c.counts = { ...c.counts, real: c.differences.filter((d) => !d.platformNormal && !d.expected).length, expected: c.differences.filter((d) => d.expected).length };
  return { check: { ...c } };
}

let figma = { connected: false, user: null };
let designSettings = { designChecks: true, gate: 'report', explorePrs: false, platformChecks: true };
export function mockDesignSettings(s) {
  if (s?.figma) figma = s.figma;
  else if (s) designSettings = { ...designSettings, ...s };
  return { figma, ...designSettings };
}
let linked = { link: { url: 'https://www.figma.com/design/AbC123/Ninja-Tasks?node-id=12-34', name: 'Settings, desktop', width: 1440, height: 900, thumbUrl: img('design-settings'), linkedBy: 'acct-me', at: iso(600) }, latest: DESIGN_CHECKS[0] };
export function mockLinkDesign(_app, _path, url) {
  linked = { link: { url, name: 'Settings, desktop', width: 1440, height: 900, thumbUrl: img('design-settings'), linkedBy: 'acct-me', at: iso(0) }, latest: DESIGN_CHECKS[0] };
  return { design: linked };
}

// ---------------------------------------------------------------- one screen

const capturesOf = (path) => {
  const s = screens.find((x) => x.path === path);
  const out = [];
  if (s?.capture) {
    out.push({ id: `${path}-1`, platform: 'web', device: 'desktop', source: 'explore', url: s.capture.url, width: s.capture.width, height: s.capture.height, at: iso(12) });
    out.push({ id: `${path}-2`, platform: 'web', device: 'desktop', source: 'test', url: s.capture.url, width: s.capture.width, height: s.capture.height, at: iso(120) });
  }
  if (path === '/settings') {
    out.push({ id: 'ios-1', platform: 'ios', device: 'iPhone 17', source: 'explore', url: img('ios-settings'), width: 402, height: 874, at: iso(13) });
    out.push({ id: 'and-1', platform: 'android', device: 'Pixel 9', source: 'explore', url: img('android-settings'), width: 402, height: 874, at: iso(13) });
  }
  if (path === '/') {
    out.push({ id: 'ios-2', platform: 'ios', device: 'iPhone 17', source: 'test', url: img('ios-tasks'), width: 402, height: 874, at: iso(40) });
    out.push({ id: 'and-2', platform: 'android', device: 'Pixel 9', source: 'test', url: img('android-tasks'), width: 402, height: 874, at: iso(40) });
  }
  return out;
};
export function mockScreen(_app, path) {
  const s = screens.find((x) => x.path === path) || { path };
  const title = (p) => screens.find((x) => x.path === p)?.title || null;
  const move = (m, p) => ({ path: p, title: title(p), tests: m.tests, explores: m.explores, via: m.via.map((v) => v[0]) });
  return { screen: {
    path, title: s.title, url: s.url, platform: 'web', foundBy: s.foundBy || 'test', firstSeenAt: iso(5000), lastSeenAt: iso(12), explorations: s.explored ? 3 : 0,
    captures: capturesOf(path),
    movesIn: moves.filter((m) => m.to === path).map((m) => move(m, m.from)),
    movesOut: moves.filter((m) => m.from === path).map((m) => move(m, m.to)),
    problems: problems.filter((p) => p.path === path),
    design: path === '/settings' ? linked : null,
    compares: path === '/settings' ? [PLATFORM_CHECKS[0]] : [],
  } };
}

// ---------------------------------------------------------------- explorations

const accounts = [{ id: 'a1', label: 'QA user', isDefault: true }, { id: 'a2', label: 'Admin', isDefault: false }];
export const mockMapOptions = () => ({
  apps: [], app: APP,
  addresses: [{ value: 'https://ninja-tasks.vercel.app', label: 'Staging', hint: 'https://ninja-tasks.vercel.app' },
    { value: 'https://ninja-tasks-git-kan-9.vercel.app', label: 'Preview of pull request #9', hint: 'https://ninja-tasks-git-kan-9.vercel.app' }],
  accounts,
  builds: { android: [{ id: 'b1', name: 'Ninja Tasks', version: '1.4.0', commit: 'a1b2c3d', at: iso(300) }], ios: [{ id: 'b2', name: 'Ninja Tasks', version: '1.4.0', commit: 'a1b2c3d', at: iso(300) }] },
  defaults: { explorers: 3, minutes: 10, strategy: 'balanced', avoid: 'Deleting accounts or shared data, payments and purchases, sending emails or messages to real people, inviting users, changing team or billing settings' },
  minutes: [5, 10, 15, 20, 25], maxExplorers: 5, running: null,
});

const STEPS = ['Opening the app', 'Click link “Settings”', 'Mapped Settings', 'Click link “Payment methods”', 'Mapped Billing', 'Type “Groceries” into textbox “New task”', 'Click button “Add task”', 'Mapped Tasks', 'Problem: Save does nothing when the title is empty'];
let exploration = null;
let ticks = 0;
const explorer = (i, state, focus) => ({
  runId: `run-x${i}`, explorer: i, state, stateLabel: { running: 'Exploring', finished: 'Done', queued: 'Getting ready' }[state], screens: ['desktop'], focus,
  account: 'QA user', visited: state === 'finished' ? 4 + i : Math.min(6, 1 + Math.floor(ticks / 2) + i), problems: state === 'finished' ? (i === 1 ? 2 : 1) : Math.floor(ticks / 4),
  lastStep: STEPS[(ticks + i * 3) % STEPS.length], live: state === 'running', startedAt: iso(4), finishedAt: state === 'finished' ? iso(1) : null, error: null,
});
function build(state) {
  const foci = ['Tasks and the task list', 'Settings and billing', 'Archive and search'];
  return {
    id: 'ex1', app: APP, appLabel: 'ninja-tasks', address: 'https://ninja-tasks.vercel.app', screens: ['desktop'], state, trigger: 'manual', minutes: 10, strategy: 'balanced', focus: null,
    createdAt: iso(state === 'running' ? 4 : 50), finishedAt: state === 'running' ? null : iso(38), startedBy: 'acct-me',
    explorers: foci.map((f, i) => explorer(i + 1, state === 'running' ? (ticks > 10 + i * 2 ? 'finished' : 'running') : 'finished', f)),
    summary: state === 'running' ? { screens: Math.min(8, 3 + added), newScreens: screens.slice(4, 4 + Math.max(0, added - 1)).map((s) => ({ path: s.path, title: s.title })), problems: Math.min(5, Math.floor(ticks / 2)) }
      : { screens: 8, newScreens: [{ path: '/settings', title: 'Settings' }, { path: '/settings/billing', title: 'Billing' }, { path: '/help', title: 'Page not found' }], problems: 5, high: 3,
        notes: { 1: 'Covered the task list, adding and editing tasks. Saving a task with an empty title silently does nothing.', 2: 'Covered settings and billing. The invoices request fails with a 500.', 3: 'Covered the archive. Nothing broken there.' } },
  };
}
export function mockExplorations() {
  const running = new URLSearchParams(window.location.search).get('explore') === 'running';
  exploration = exploration || build(running ? 'running' : 'finished');
  return { explorations: [exploration], running: exploration.state === 'running' ? exploration : null };
}
export function mockExploration() {
  ticks += 1;
  if (ticks % 2 === 0) added += 1;
  if (exploration?.state === 'running') exploration = build(ticks > 16 ? 'finished' : 'running');
  return { exploration };
}
export function mockStartExploration() {
  ticks = 0;
  added = 0;
  exploration = build('running');
  return { exploration };
}
export function mockStopExploration() {
  exploration = { ...build('finished'), state: 'cancelled' };
  return { exploration };
}
