import React from 'react';
import { createRoot } from 'react-dom/client';
import { view } from '@forge/bridge';
import App from './App.jsx';
import './styles.css';

// Follow Jira's light or dark theme through the design token CSS variables.
view.theme.enable().catch(() => {});

createRoot(document.getElementById('root')).render(<App />);
