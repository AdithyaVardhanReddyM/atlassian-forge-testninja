import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const src = (p) => fileURLToPath(new URL(p, import.meta.url));

// Forge serves Custom UI from a sub-path, so every asset URL must be relative.
// In `vite` dev mode, @forge/bridge is replaced by a stand-in so the panel renders in a normal
// browser with fixture data (src/mock.js). Production builds use the real bridge.
export default defineConfig(({ command }) => ({
  plugins: [react(), tailwindcss()],
  base: './',
  resolve: {
    alias: {
      '@': src('./src'),
      ...(command === 'serve' ? { '@forge/bridge': src('./src/dev-bridge.js') } : {}),
    },
  },
  build: { outDir: 'dist', emptyOutDir: true, sourcemap: false },
}));
