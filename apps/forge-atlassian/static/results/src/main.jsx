import React, { Suspense, lazy, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { view } from '@forge/bridge';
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
//   testninja-project                          the same page as a tab in each project
//   testninja-activity                         the TestNinja tab in a work item's Activity
//   testninja-*-action                         Jira Automation action forms (work items and suites)
//   testninja-cf-macro, -cf-byline, -cf-check  Confluence: results macro, byline, text check
//   testninja-cf-suite                          Confluence: create a test suite from a page
//   testninja-cf-quality                        Confluence: the quality report's charts
//   testninja-bb-card                           Bitbucket: the card on a pull request (Bitbucket app)
// Each view is its own chunk, so a byline or a gadget does not load the app map's code.
const App = lazy(() => import('./App.jsx'));
const Settings = lazy(() => import('./Settings.jsx'));
const Gadget = lazy(() => import('./jira/Gadget.jsx'));
const Bulk = lazy(() => import('./jira/Bulk.jsx'));
const Hub = lazy(() => import('./jira/Hub.jsx'));
const Activity = lazy(() => import('./jira/Activity.jsx'));
const AutomationForm = lazy(() => import('./jira/AutomationForm.jsx'));
const Macro = lazy(() => import('./confluence/Macro.jsx'));
const Byline = lazy(() => import('./confluence/Byline.jsx'));
const Check = lazy(() => import('./confluence/Check.jsx'));
const SuiteFromPage = lazy(() => import('./confluence/SuiteFromPage.jsx'));
const QualityMacro = lazy(() => import('./confluence/QualityMacro.jsx'));
const PullRequestCard = lazy(() => import('./bitbucket/PullRequestCard.jsx'));
const VIEWS = [
  ['testninja-settings', Settings],
  ['testninja-gadget-', Gadget],
  ['testninja-bulk-', Bulk],
  ['testninja-page', Hub],
  ['testninja-activity', Activity],
  ['run-action', AutomationForm],
  ['result-action', AutomationForm],
  ['testninja-cf-macro', Macro],
  ['testninja-cf-byline', Byline],
  ['testninja-cf-check', Check],
  ['testninja-cf-suite', SuiteFromPage],
  ['testninja-cf-quality', QualityMacro],
  ['testninja-bb-card', PullRequestCard],
];

function Root() {
  const [ctx, setCtx] = useState(null);
  useEffect(() => {
    view.getContext().then((c) => setCtx(c || {})).catch(() => setCtx({}));
  }, []);
  if (ctx === null) return null;
  const moduleKey = ctx.moduleKey || '';
  // A project's TestNinja tab is the TestNinja page, fixed to that project.
  if (moduleKey.includes('testninja-project')) {
    return <Suspense fallback={null}><Hub fixedProject={ctx.extension?.project?.key || null} /></Suspense>;
  }
  const View = (VIEWS.find(([key]) => moduleKey.includes(key)) || [null, App])[1];
  const own = View === App || View === Settings || View === Hub;
  return (
    <Suspense fallback={null}>
      {own ? <View /> : <TooltipProvider><View moduleKey={moduleKey} context={ctx} /></TooltipProvider>}
    </Suspense>
  );
}

createRoot(document.getElementById('root')).render(<Root />);
