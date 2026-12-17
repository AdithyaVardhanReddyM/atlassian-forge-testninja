# TestNinja for Jira and Confluence (Forge app)

One installation covers Jira (required) and Confluence (optional). Everything TestNinja does runs
on the TestNinja service (`services/backend`, Cloud Run) through Forge Remote: every module's
resolver is the `testninja-remote` endpoint, and the backend checks the Forge invocation token on
each call.

- `manifest.yml`: the modules. Jira: work item panel and collapsed section (with a lozenge), the
  TestNinja tab in Activity, the TestNinja page and a tab in every project, custom fields and
  JQL fields, workflow validators, the development panel, dashboard gadgets, bulk actions,
  Automation actions, the command palette, the Rovo agent, skill and actions. Confluence: the
  results and quality macros (a pasted TestNinja link becomes live results), the byline, "Create
  a test suite" and "Check on the app".
- `static/results`: one Custom UI bundle (React, Vite, Tailwind) for every module; `main.jsx`
  picks the view by module key and loads each view as its own chunk. The build also copies the
  bundle into `../forge-bitbucket` for its pull request card.
- `src/index.js`: the only Forge-hosted function, which reads the work item's TestNinja issue
  property for the lozenge in the collapsed section.

## Build and deploy

```bash
npm install && npm --prefix static/results install
npm run build                 # the Custom UI bundle (also copied into ../forge-bitbucket)
npm test                      # the lozenge's wording
forge deploy -e development
```

`npm --prefix static/results run dev` serves every view with fixture data (`src/mock.js`):
`?mock=settings`, `?module=<module key>`, `?mock=rich` and the other cases listed in
`src/dev-bridge.js` and `src/mock.js`.
