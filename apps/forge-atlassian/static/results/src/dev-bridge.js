// Stand-in for @forge/bridge during `npm run dev` only (see vite.config.js). The real bridge
// throws on import outside Jira.
//
// ?mock=settings opens the settings page; ?module=<module key> opens any other module (a gadget,
// the bulk action, the TestNinja page, a Confluence macro, byline or text check), and
// ?entry=edit opens a module's configuration view.
const params = () => new URLSearchParams(window.location.search);
const EXTENSIONS = {
  'testninja-cf-macro': () => ({ type: 'macro', content: { id: '98305' }, space: { key: 'ENG' }, config: { mode: 'epic', value: 'KAN-5' } }),
  'testninja-cf-byline': () => ({ type: 'confluence:contentBylineItem', content: { id: '98305' }, space: { key: 'ENG' } }),
  'testninja-cf-check': () => ({ type: 'confluence:contextMenu', selectedText: 'Completed tasks can be archived in one go from the list menu.', content: { id: '98305' } }),
  'testninja-bulk-search': () => ({ issueKeys: ['KAN-2', 'KAN-3', 'KAN-4'], jql: 'project = KAN' }),
  'testninja-bulk-sprint': () => ({ sprint: { id: 3, state: 'active' }, board: { id: 1 }, project: { key: 'KAN' } }),
  'testninja-gadget-awaiting': () => ({ gadgetConfiguration: { project: '' } }),
  'testninja-bb-card': () => ({ type: 'bitbucket:repoPullRequestCard', repository: { uuid: '{repo-1}' }, pullRequest: { id: 4 } }),
  'testninja-project': () => ({ type: 'jira:projectPage', project: { key: 'KAN' } }),
  'testninja-activity': () => ({ type: 'jira:issueActivity', issue: { key: 'KAN-2' }, project: { key: 'KAN' } }),
};
export const view = {
  getContext: async () => {
    const p = params();
    if (p.get('mock') === 'settings') return { moduleKey: 'testninja-settings', extension: {} };
    const module = p.get('module');
    if (module) {
      const ext = (EXTENSIONS[module] || (() => ({})))();
      return { moduleKey: module, extension: { ...ext, entryPoint: p.get('entry') || undefined }, siteUrl: 'https://example.atlassian.net' };
    }
    return { moduleKey: 'testninja-issue-panel', extension: { issue: { key: 'KAN-1' } } };
  },
  theme: { enable: async () => {} },
  submit: async (data) => { console.log('view.submit', data); },
  // A global page's own address: ?path=/coverage opens that view of the TestNinja page.
  createHistory: async () => ({
    location: { pathname: params().get('path') || '/' },
    push: (path) => { const p = params(); p.set('path', path); window.history.replaceState(null, '', `?${p}`); },
    listen: () => () => {},
  }),
  close: async () => { console.log('view.close'); },
};
export const router = { open: async (url) => { window.open(url, '_blank', 'noopener'); }, navigate: async (url) => { window.open(url, '_blank', 'noopener'); } };
export const events = { on: async () => ({ unsubscribe: () => {} }) };
export const invokeRemote = async () => { throw new Error('invokeRemote is not available in dev'); };
export const requestJira = async (path) => ({ ok: true, json: async () => ({ displayName: path.includes('acct-me') ? 'You' : 'Priya Sharma' }) });
// Rovo chat (the TestNinja page's "Ask TestNinja in Rovo").
