// Diagram definitions. Each returns nothing; it draws through D.
window.DIAGRAMS = {
  // 1. One pull request, from the ticket to the merge
  'd1-pull-request-flow': () => {
    const { card, arrow, chip, eyebrow, C } = D;
    const W = 330, H = 128;
    const c1 = 0, c2 = 420, c3 = 870, c4 = 1300;
    const rows = [110, 268, 426, 584];
    eyebrow(c1, 60, 'The work');
    eyebrow(c2, 60, 'TestNinja');
    eyebrow(c3, 60, 'Where it tests');
    eyebrow(c4, 60, 'What the team sees');

    card(c1, rows[0], W, H, { logos: ['jira'], title: 'Jira work item', sub: 'The acceptance criteria say what done means. None yet? TestNinja drafts them and asks.' });
    card(c1, rows[1], W, H, { logos: ['confluence'], title: 'Confluence', sub: 'Linked specs, the testing guide, known issues. Read before every run.' });
    card(c1, rows[2], W, H, { logos: ['bitbucket', 'github-icon'], title: 'Pull request opened', sub: 'The branch names the work item. The preview for this commit is found on any hosting.' });

    // TestNinja
    const ty = 200, th = 420;
    D.rect(c2, ty, W + 20, th, { stroke: C.orange, r: 16 });
    D.logo('testninja', c2 + 24, ty + 26, 44);
    D.text(c2 + 80, ty + 34, 'TestNinja', { size: 26, color: C.orangeDark });
    const steps = [
      ['Plans', 'a check for every criterion'],
      ['Signs in', 'with a saved test account per role'],
      ['Uses the app', 'like a person: clicks, types, swipes'],
      ['Records', 'every step, with logs and screenshots'],
      ['Compares with main', 'so only new failures block'],
    ];
    let sy = ty + 104;
    for (const [a, b] of steps) {
      D.text(c2 + 26, sy, a, { size: 17, color: C.ink });
      D.text(c2 + 26, sy + 23, b, { size: 15, color: C.sub });
      sy += 60;
    }

    card(c3, rows[0], W, H, { logos: ['chrome', 'firefox', 'microsoft-edge', 'safari'], title: 'Browsers', sub: 'Desktop, tablet and phone sizes in cloud sandboxes. Watch it live.' });
    card(c3, rows[1], W, H, { logos: ['apple', 'android-icon'], title: 'Phones', sub: 'The pull request\u2019s own iOS and Android builds on cloud devices.' });
    card(c3, rows[2], W, H, { logos: [], title: 'APIs behind the page', sub: 'Calls them with the team\u2019s headers and checks they match the UI.' });
    card(c3, rows[3], W, H, { logos: [], title: '27 countries', sub: 'Real exit machines, in the local language, currency and time zone.' });

    card(c4, rows[0], W, H, { logos: ['bitbucket', 'github-icon'], title: 'Pull request', sub: 'One comment with every result. The merge check stays red until approved.' });
    card(c4, rows[1], W, H, { logos: ['jira'], title: 'Work item report', sub: 'Recording per criterion, failure analysis, the likely line, approval.' });
    card(c4, rows[2], W, H, { logos: ['confluence'], title: 'Test report page', sub: 'One page per epic. Spec sentences the app now contradicts get a comment.' });
    card(c4, rows[3], W, H, { logos: ['rovo', 'model-context-protocol-icon'], title: 'Agents', sub: 'Ask Rovo what failed. Coding agents read failures over MCP.' });

    // in
    const inY = [rows[0] + H / 2, rows[1] + H / 2, rows[2] + H / 2];
    const tnY = [300, 410, 520];
    inY.forEach((y, i) => arrow([[c1 + W, y], [c1 + W + 45, y], [c1 + W + 45, tnY[i]], [c2, tnY[i]]]));
    // out to test targets (bus)
    const busX = c2 + W + 20 + 50;
    rows.forEach((r) => arrow([[c2 + W + 20, 410], [busX, 410], [busX, r + H / 2], [c3, r + H / 2]]));
    // to what the team sees
    rows.forEach((r) => arrow([[c3 + W, r + H / 2], [c4, r + H / 2]]));
    // approve and merge
    const my = 760;
    card(c4, my, W, 110, { logos: ['bitbucket', 'github-icon', 'jira'], title: 'Approve, then merge', sub: 'Approval belongs to the tested commit.' });
    arrow([[c4 + W / 2, rows[3] + H], [c4 + W / 2, my]]);
    // new commit loop
    const lx = c2 + (W + 20) / 2;
    arrow([[c4, my + 55], [lx, my + 55], [lx, ty + th]], { dash: true });
    chip((c4 + lx) / 2, my + 55, 'New commit pushed: tested again, old approval cleared');
  },

  // 2. Architecture
  'd2-architecture': () => {
    const { card, arrow, chip, eyebrow, C } = D;
    eyebrow(0, -34, 'Where people work');
    const A = [
      [['jira'], 'Jira', 'Panel, activity tab, For you page, workflow rules, fields, gadgets, Automation'],
      [['confluence'], 'Confluence', 'Macro, byline, selection menu, page action, report pages'],
      [['atlassian'], 'Service Management', 'Customer report panel on each request'],
      [['rovo'], 'Rovo', 'Assignable agent over A2A, actions and a skill'],
      [['bitbucket'], 'Bitbucket', 'Merge check and pull request card'],
    ];
    A.forEach(([l, t, sub], i) => {
      const y = i * 118;
      card(0, y, 300, 102, { logos: l, title: t, sub, logoH: 22, titleSize: 18, subSize: 14, pad: 16 });
      arrow([[300, y + 51], [340, y + 51], [340, 280], [380, 280]]);
    });
    card(380, 150, 280, 260, { accent: true, logos: ['testninja'], logoH: 30, title: 'Forge apps', sub: 'One app for Jira, Confluence and Rovo, one for Bitbucket. Custom UI in React plus UI Kit. Every call goes to the backend through Forge Remote with a signed invocation token.' });
    // backend
    card(740, 200, 360, 220, { logos: ['google-cloud-run', 'python', 'fastapi-icon'], title: 'Backend', sub: 'FastAPI on Cloud Run. Pull requests, previews, runs, approvals and merge checks. Writes to Jira and Confluence. Serves the MCP server, the A2A agent and Rovo chat.' });
    arrow([[660, 310], [740, 310]]);
    chip(700, 292, 'Forge Remote', { size: 12 });
    card(740, 0, 170, 120, { logos: ['neon-icon'], title: 'Neon', sub: 'Postgres for runs, results and approvals', subSize: 14, pad: 14 });
    card(930, 0, 170, 120, { logos: ['google-cloud'], title: 'Storage', sub: 'Recordings, screenshots, logs', subSize: 14, pad: 14 });
    arrow([[825, 200], [825, 120]], { both: true });
    arrow([[1015, 200], [1015, 120]], { both: true });
    // runner
    card(1180, 200, 340, 220, { logos: ['google-cloud-run', 'adk'], title: 'Runner', sub: 'One Cloud Run job per run. A Google ADK agent plans the checks, drives the browser or phone, judges each result and analyses failures.' });
    arrow([[1100, 290], [1180, 290]]);
    chip(1140, 272, 'starts', { size: 12 });
    arrow([[1180, 380], [1100, 380]], { dash: true });
    chip(1140, 362, 'events', { size: 12 });
    card(1180, 0, 340, 120, { logos: ['testninja', 'openai-icon', 'anthropic-icon', 'google-gemini-icon'], title: 'AI model', sub: 'TestNinja\u2019s own by default, or the team\u2019s provider and key', subSize: 14 });
    arrow([[1350, 200], [1350, 120]]);
    // targets
    eyebrow(1600, -34, 'Where tests run');
    card(1600, 0, 340, 165, { logos: ['daytona'], logoH: 20, title: '', sub: 'Sandboxes run agent-browser with Chrome, Firefox and Edge. Live stream, recording, network and console logs. Exit machines in 27 countries.' });
    card(1600, 185, 340, 140, { logos: ['limrun', 'apple', 'android-icon'], title: 'Cloud phones', sub: 'iOS simulator and Android emulator with the pull request\u2019s builds, driven by agent-device.' });
    card(1600, 345, 340, 100, { logos: ['safari'], title: 'Safari', sub: 'On a cloud iPhone, next to the desktop browsers', subSize: 14 });
    [82, 255, 395].forEach((y) => arrow([[1520, 310], [1560, 310], [1560, y], [1600, y]]));
    // bottom inputs
    D.text(0, 620, 'WHAT TELLS TESTNINJA\nABOUT A PULL REQUEST', { size: 13, color: C.orange, lh: 1.5 });
    const B = [
      [['github-icon'], 'GitHub App', 'Pull request events, check runs, comments'],
      [['github-actions', 'bitbucket'], 'CI step', 'Pipe, Action or curl: preview address and app builds'],
      [['vercel-icon', 'netlify-icon'], 'Preview hosts', 'Deployments, address rules, any hosting'],
      [['model-context-protocol-icon', 'claude-icon', 'cursor-icon', 'github-copilot'], 'Coding agents', 'run_tests, get_failures and eight more tools over MCP'],
    ];
    B.forEach(([l, t, sub], i) => {
      const x = 740 + i * 300;
      card(x, 590, 280, 124, { logos: l, title: t, sub, logoH: 22, titleSize: 18, subSize: 14, pad: 16 });
      arrow([[x + 140, 590], [x + 140, 505], [920, 505], [920, 420]], { both: i === 3 });
    });
  },

  // 3. Beyond the pull request
  'd3-beyond-the-pr': () => {
    const { card, arrow, chip, lane, C } = D;
    const LW = 1390;
    // lane 1
    lane(0, 0, LW, 330, 'The whole app, every day');
    const cw = 300, ch = 112, xs = [30, 370, 710, 1050];
    const r1 = 60, r2 = 196;
    card(xs[0], r1, cw, ch, { logos: ['confluence'], title: 'Spec page', sub: 'One page action creates a test suite from it.' });
    card(xs[1], r1, cw, ch, { logos: ['testninja'], title: 'Test suite', sub: 'Tests proposed by using the app, grouped by flow.' });
    card(xs[2], r1, cw, ch, { logos: ['chrome', 'firefox', 'microsoft-edge'], title: 'Runs every day', sub: 'With its own Confluence page, updated after each run.' });
    card(xs[0], r2, cw, ch, { logos: ['testninja'], title: 'Explorer agents', sub: 'Up to five, each with its own area, account and a never-touch list.' });
    card(xs[1], r2, cw, ch, { title: 'App map', sub: 'Every screen they reached, and which controls tests touch.' });
    card(xs[2], r2, cw, ch, { logos: ['jira'], title: 'Problems', sub: 'Errors, 500s, dead links, unnamed buttons. One click files a bug.' });
    card(xs[3], r2, cw, ch, { title: 'Gaps', sub: 'Controls no test touches. Pick them and TestNinja writes the tests.' });
    arrow([[xs[0] + cw, r1 + ch / 2], [xs[1], r1 + ch / 2]]);
    arrow([[xs[1] + cw, r1 + ch / 2], [xs[2], r1 + ch / 2]]);
    arrow([[xs[0] + cw, r2 + ch / 2], [xs[1], r2 + ch / 2]]);
    arrow([[xs[1] + cw, r2 + ch / 2], [xs[2], r2 + ch / 2]]);
    arrow([[xs[1] + cw / 2, r2 + ch], [xs[1] + cw / 2, r2 + ch + 12], [xs[3] + cw / 2, r2 + ch + 12], [xs[3] + cw / 2, r2 + ch]]);
    arrow([[xs[3] + cw / 2, r2], [xs[3] + cw / 2, r1 + ch / 2], [xs[2] + cw + 0, r1 + ch / 2]], { dash: true });
    chip(xs[3] + cw / 2, r1 + ch / 2 + 22, 'new tests join the suite and run daily');
    // lane 2
    const y2 = 370;
    lane(0, y2, LW, 290, 'Real customers');
    const steps = [
      [['atlassian'], 'Request', 'A customer writes to the service desk.'],
      [['testninja'], 'Reproduced', 'Her words become steps and checks, run on the live site.'],
      [['jira'], 'Bug filed', 'Her checks become its acceptance criteria.'],
      [['bitbucket', 'github-icon'], 'Fix tested', 'Her checks, plus suite tests the change touches.'],
      [[], 'Approved', 'The tested commit is approved and merged.'],
      [['atlassian'], 'Reply drafted', 'The support agent edits it and sends it.'],
    ];
    const sw = 200, sg = 30;
    steps.forEach(([l, t, sub], i) => {
      const x = 30 + i * (sw + sg);
      card(x, y2 + 60, sw, 140, { logos: l, title: t, sub, logoH: 20, titleSize: 17, subSize: 14, pad: 16 });
      if (i) arrow([[x - sg, y2 + 130], [x, y2 + 130]]);
    });
    const lastX = 30 + 5 * (sw + sg) + sw / 2;
    arrow([[lastX, y2 + 200], [lastX, y2 + 240], [30 + sw / 2, y2 + 240], [30 + sw / 2, y2 + 200]], { dash: true });
    chip((lastX + 30 + sw / 2) / 2, y2 + 240, 'every step is an internal note on the request');
    // lane 3
    const y3 = 700;
    lane(0, y3, LW, 300, 'Releases');
    card(30, y3 + 60, 330, 130, { logos: ['jira'], title: 'Release created', sub: 'A Jira Automation rule runs the release smoke suite on staging.' });
    card(420, y3 + 60, 330, 130, { logos: ['testninja'], title: 'Suite runs', sub: 'The result is posted on the release, the report under related work.' });
    card(810, y3 + 50, 360, 110, { logos: ['rovo'], title: 'Ask Rovo', sub: '\u201cIs the Winter release ready?\u201d Not yet: 12 of 17 pass.' });
    card(810, y3 + 175, 360, 100, { logos: ['confluence'], title: 'Release checklist', sub: 'Live results through the TestNinja macro.' });
    arrow([[360, y3 + 125], [420, y3 + 125]]);
    [y3 + 105, y3 + 225].forEach((y) => arrow([[750, y3 + 125], [780, y3 + 125], [780, y], [810, y]]));
  },

  // 4. Forge modules
  'd4-forge-modules': () => {
    const { card, arrow, C } = D;
    const list = (a) => a.join('\n');
    card(0, 0, 380, 310, { logos: ['jira'], title: 'Jira', sub: list(['Results panel on every work item', 'Status lozenge at a glance', 'TestNinja tab in Activity', 'TestNinja page: For you, report, app map, suites, approvals', 'Approved-before-Done workflow rules', 'Fields and JQL for filters and boards', 'Dashboard gadgets', 'Jira Automation actions', 'Test a whole sprint or a search', 'Builds in the development panel']) });
    card(0, 340, 380, 120, { logos: ['atlassian'], title: 'Service Management', sub: list(['Customer report panel', 'Internal notes and a drafted reply']) });
    card(460, 0, 340, 116, { logos: ['bitbucket'], title: 'Bitbucket', sub: list(['Merge check', 'TestNinja card on the pull request']) });
    D.rect(500, 190, 260, 120, { stroke: C.orange, r: 16 });
    D.logo('testninja', 524, 222, 52);
    D.text(590, 234, 'TestNinja', { size: 26, color: C.orangeDark });
    card(460, 370, 340, 136, { logos: ['github-icon', 'model-context-protocol-icon', 'slack-icon', 'microsoft-teams'], title: 'Beyond Atlassian', sub: list(['GitHub check runs and comments', 'MCP server for coding agents', 'Slack, Teams and Google Chat']) });
    card(880, 0, 380, 190, { logos: ['confluence'], title: 'Confluence', sub: list(['TestNinja macro: live results', 'Byline: how the page\u2019s work is doing', 'Check a sentence on the app', 'Create a test suite from a page', 'Report, suite and app map pages']) });
    card(880, 220, 380, 160, { logos: ['rovo'], title: 'Rovo', sub: list(['Agent connector: assign, mention, chat', 'Add it to a board column', 'Actions: run, read results, suites', 'Skill: test suites for any agent']) });
    // hub arrows
    arrow([[500, 250], [440, 250], [440, 165], [380, 165]]);
    arrow([[500, 250], [440, 250], [440, 400], [380, 400]]);
    arrow([[630, 190], [630, 116]]);
    arrow([[630, 310], [630, 370]]);
    arrow([[760, 250], [820, 250], [820, 95], [880, 95]]);
    arrow([[760, 250], [820, 250], [820, 300], [880, 300]]);
  },
};
