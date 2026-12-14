import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { view } from '@forge/bridge';
import App from './App.jsx';
import Settings from './Settings.jsx';
import './styles.css';

// Follow Jira's light or dark theme through the design token CSS variables.
try { view.theme.enable().catch(() => {}); } catch { /* outside Jira */ }

// One bundle serves two modules: the issue panel and the admin settings page.
function Root() {
  const [moduleKey, setModuleKey] = useState(null);
  useEffect(() => {
    view.getContext().then((ctx) => setModuleKey(ctx?.moduleKey || '')).catch(() => setModuleKey(''));
  }, []);
  if (moduleKey === null) return null;
  return moduleKey.endsWith('testninja-settings') ? <Settings /> : <App />;
}

createRoot(document.getElementById('root')).render(<Root />);
