import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { view } from '@forge/bridge';
import App from './App.jsx';
import Settings from './Settings.jsx';
import Gadget from './jira/Gadget.jsx';
import Bulk from './jira/Bulk.jsx';
import Hub from './jira/Hub.jsx';
import AutomationForm from './jira/AutomationForm.jsx';
import Macro from './confluence/Macro.jsx';
import Byline from './confluence/Byline.jsx';
import Check from './confluence/Check.jsx';
import SuiteFromPage from './confluence/SuiteFromPage.jsx';
import QualityMacro from './confluence/QualityMacro.jsx';
import { TooltipProvider } from '@/components/ui/overlays';
import './styles.css';

// Follow Jira's light or dark theme through the design token CSS variables.
try { view.theme.enable().catch(() => {}); } catch { /* outside Jira */ }

// Remember whether the last input was a key press or a pointer, so styles.css shows focus
// rings only to keyboard users. Shortcuts with Cmd, Ctrl or Alt (a screenshot, say) don't count.
const html = document.documentElement;
window.addEventListener('keydown', (e) => {
  if (!e.metaKey && !e.ctrlKey && !e.altKey) html.dataset.input = 'keyboard';
}, true);
window.addEventListener('pointerdown', () => { html.dataset.input = 'pointer'; }, true);

// One bundle serves every module; the module key says which view to show.
//   testninja-issue-panel, testninja-context   the results panel on a work item
//   testninja-settings                         the admin settings page
//   testninja-gadget-*                         dashboard gadgets (view and edit)
//   testninja-bulk-*                           test many work items (search, sprint, backlog)
//   testninja-page                             the TestNinja page in Jira
//   testninja-run-action, -result-action       Jira Automation action forms
//   testninja-cf-macro, -cf-byline, -cf-check  Confluence: results macro, byline, text check
//   testninja-cf-suite                          Confluence: create a test suite from a page
//   testninja-cf-quality                        Confluence: the quality report's charts
const VIEWS = [
  ['testninja-settings', () => Settings],
  ['testninja-gadget-', () => Gadget],
  ['testninja-bulk-', () => Bulk],
  ['testninja-page', () => Hub],
  ['testninja-run-action', () => AutomationForm],
  ['testninja-result-action', () => AutomationForm],
  ['testninja-cf-macro', () => Macro],
  ['testninja-cf-byline', () => Byline],
  ['testninja-cf-check', () => Check],
  ['testninja-cf-suite', () => SuiteFromPage],
  ['testninja-cf-quality', () => QualityMacro],
];

function Root() {
  const [ctx, setCtx] = useState(null);
  useEffect(() => {
    view.getContext().then((c) => setCtx(c || {})).catch(() => setCtx({}));
  }, []);
  if (ctx === null) return null;
  const moduleKey = ctx.moduleKey || '';
  const View = (VIEWS.find(([key]) => moduleKey.includes(key)) || [null, () => App])[1]();
  if (View === App || View === Settings || View === Hub) return <View />;
  return <TooltipProvider><View moduleKey={moduleKey} context={ctx} /></TooltipProvider>;
}

createRoot(document.getElementById('root')).render(<Root />);
