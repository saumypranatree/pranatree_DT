import { readFileSync } from 'node:fs';
import type { ServerResponse } from 'node:http';
import { fileURLToPath } from 'node:url';
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

/** The repo's placeholder data file (single source; never copied into dashboard/ in git). */
const DATA_FILE = fileURLToPath(new URL('../data/dt_data.json', import.meta.url));
const DATA_URL = '/data/dt_data.json';

function serveData(res: ServerResponse) {
  try {
    const body = readFileSync(DATA_FILE); // read on every request: edits show up without a restart
    res.setHeader('Content-Type', 'application/json');
    res.setHeader('Cache-Control', 'no-store');
    res.end(body);
  } catch (err) {
    res.statusCode = 404;
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ error: `cannot read ${DATA_FILE}: ${String(err)}` }));
  }
}

/** Serves ../data/dt_data.json at /data/dt_data.json (dev + preview) and emits it into dist/data/ on build. */
function twinDataPlugin(): Plugin {
  return {
    name: 'twin-data',
    configureServer(server) {
      server.middlewares.use(DATA_URL, (_req, res) => serveData(res));
    },
    configurePreviewServer(server) {
      server.middlewares.use(DATA_URL, (_req, res) => serveData(res));
    },
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'data/dt_data.json', source: readFileSync(DATA_FILE) });
    },
  };
}

export default defineConfig({
  plugins: [react(), twinDataPlugin()],
  server: { port: 5174, strictPort: true, host: true },
  preview: { port: 5174, strictPort: true, host: true },
});
