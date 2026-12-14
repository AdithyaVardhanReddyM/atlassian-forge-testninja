// Stand-in for @forge/bridge during `npm run dev` only (see vite.config.js). The real bridge
// throws on import outside Jira.
export const view = {
  getContext: async () => (new URLSearchParams(window.location.search).get('mock') === 'settings'
    ? { moduleKey: 'testninja-settings', extension: {} }
    : { moduleKey: 'testninja-issue-panel', extension: { issue: { key: 'KAN-1' } } }),
  theme: { enable: async () => {} },
};
export const router = { open: async (url) => { window.open(url, '_blank', 'noopener'); } };
export const invokeRemote = async () => { throw new Error('invokeRemote is not available in dev'); };
