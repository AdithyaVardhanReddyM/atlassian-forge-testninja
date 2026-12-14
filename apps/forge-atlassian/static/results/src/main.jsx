import React from 'react';
import { createRoot } from 'react-dom/client';
import { view } from '@forge/bridge';
import App from './App.jsx';
import './styles.css';

// Follow Jira's light or dark theme through the design token CSS variables.
if (!import.meta.env.DEV) {
  try { view.theme.enable().catch(() => {}); } catch { /* outside Jira */ }
}

createRoot(document.getElementById('root')).render(<App />);
