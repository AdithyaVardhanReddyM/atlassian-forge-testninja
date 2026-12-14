import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Forge serves Custom UI from a sub-path, so every asset URL must be relative.
// In `vite` dev mode, @forge/bridge is replaced by a stand-in so the panel renders in a normal
// browser with fixture data (src/mock.js). Production builds use the real bridge.
export default defineConfig(({ command }) => ({
  plugins: [react()],
  base: './',
  resolve: command === 'serve'
    ? { alias: { '@forge/bridge': fileURLToPath(new URL('./src/dev-bridge.js', import.meta.url)) } }
    : {},
  build: { outDir: 'dist', emptyOutDir: true, sourcemap: false },
}));
