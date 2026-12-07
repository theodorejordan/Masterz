import { readFileSync } from 'node:fs';
import { defineConfig } from 'vite';

// The versions the about tab shows: Masterz's from pyproject.toml, BeastUI's from the installed package.
const masterz = /^version\s*=\s*"([^"]+)"/m.exec(readFileSync(new URL('../pyproject.toml', import.meta.url), 'utf8'))?.[1];
const beastui = JSON.parse(readFileSync(new URL('./node_modules/@beastui/css/package.json', import.meta.url), 'utf8')).version;

// Dev: `npm run dev` on :5173, the API proxied to `uv run masterz serve --no-open` on :8765.
export default defineConfig({
  root: 'src',
  define: { __MASTERZ_VERSION__: JSON.stringify(masterz), __BEASTUI_VERSION__: JSON.stringify(beastui) },
  // Preact's JSX: https://preactjs.com/guide/v10/getting-started#integrating-into-an-existing-pipeline
  oxc: { jsx: { runtime: 'automatic', importSource: 'preact' } },
  build: { outDir: '../dist', emptyOutDir: true },
  server: { fs: { allow: ['..', '../..'] }, proxy: { '/api': 'http://127.0.0.1:8765' } },
});
