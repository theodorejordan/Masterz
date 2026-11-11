import { defineConfig } from 'vite';

// Dev: `npm run dev` on :5173, the API proxied to `uv run masterz serve --no-open` on :8765.
export default defineConfig({
  root: 'src',
  // Preact's JSX: https://preactjs.com/guide/v10/getting-started#integrating-into-an-existing-pipeline
  oxc: { jsx: { runtime: 'automatic', importSource: 'preact' } },
  build: { outDir: '../dist', emptyOutDir: true },
  server: { proxy: { '/api': 'http://127.0.0.1:8765' } },
});
