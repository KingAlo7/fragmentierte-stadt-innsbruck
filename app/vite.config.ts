import { defineConfig } from 'vite';

// Relative Pfade: dieselbe App läuft unter / (lokaler Server) und unter /<repo>/ (GitHub Pages).
// Im Entwicklungsmodus leitet Vite /staedte und /api an den lokalen stadtsim-server weiter.
export default defineConfig({
  base: './',
  server: { proxy: { '/staedte': 'http://127.0.0.1:8080', '/api': { target: 'ws://127.0.0.1:8080', ws: true } } },
  build: { outDir: 'dist', chunkSizeWarningLimit: 2000 },
});
