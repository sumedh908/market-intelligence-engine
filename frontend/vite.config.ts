import { defineConfig } from 'vite';

const DEV_SERVER_PORT = 5173;
const BACKEND_DEV_URL = 'http://localhost:8000';
const PROXIED_PATHS = ['/analyze', '/health'] as const;

// In development the browser talks to the Vite origin and Vite forwards API calls to the
// FastAPI backend, so the default same-origin API base URL (empty string) works unchanged.
const proxy = Object.fromEntries(
  PROXIED_PATHS.map((path) => [path, { target: BACKEND_DEV_URL, changeOrigin: true }]),
);

export default defineConfig({
  server: {
    port: DEV_SERVER_PORT,
    proxy,
  },
  build: {
    outDir: 'dist',
  },
});
