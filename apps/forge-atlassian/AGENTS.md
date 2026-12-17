# Working on this Forge app

- The UI is Custom UI (React 18, Vite, Tailwind, Radix), not UI Kit: import from `react`,
  `@/components/...` and `@forge/bridge`. One bundle in `static/results` serves every module.
- There are no Forge resolvers. The frontend calls the TestNinja service with `invokeRemote`
  (see `static/results/src/api.js`); add a route in `services/backend` for anything new, and a
  fixture in `src/mock.js` so the view works in `npm run dev`.
- The one Forge function (`src/index.js`) only reads an issue property. Keep new logic in the
  backend.
- Follow the design in `static/results/src/styles.css` and `components/`: white cards, plain
  status pills, the brand orange only on the main action, no tinted backgrounds or glows.
- Ask before adding scopes or egress: each one makes every site accept the change again.
