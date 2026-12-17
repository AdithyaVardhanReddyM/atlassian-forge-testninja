import { cpSync, existsSync, mkdirSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const src = (p) => fileURLToPath(new URL(p, import.meta.url));

// The Bitbucket app (apps/forge-bitbucket) serves the same bundle for its pull request card, and
// Forge only uploads files inside an app's own folder: copy the build there.
const bitbucketCopy = () => ({
  name: 'testninja-bitbucket-copy',
  apply: 'build',
  closeBundle() {
    const app = src('../../../forge-bitbucket');
    if (!existsSync(app)) return;
    const out = `${app}/static/results/dist`;
    rmSync(out, { recursive: true, force: true });
    mkdirSync(out, { recursive: true });
    cpSync(src('./dist'), out, { recursive: true });
  },
});

// Forge serves Custom UI from a sub-path, so every asset URL must be relative.
// In `vite` dev mode, @forge/bridge is replaced by a stand-in so the panel renders in a normal
// browser with fixture data (src/mock.js). Production builds use the real bridge.
export default defineConfig(({ command }) => ({
  plugins: [react(), tailwindcss(), bitbucketCopy()],
  base: './',
  resolve: {
    alias: {
      '@': src('./src'),
      ...(command === 'serve' ? { '@forge/bridge': src('./src/dev-bridge.js') } : {}),
    },
  },
  build: { outDir: 'dist', emptyOutDir: true, sourcemap: false },
}));
