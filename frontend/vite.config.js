import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';
export default defineConfig({
  plugins: [react()], server: { port: 5173, strictPort: true }, preview: { port: 4173 },
  worker: { format: 'es' },
  resolve: { alias: { '@iris/browser-api': fileURLToPath(new URL(process.env.VITE_BROWSER_LOCAL === 'true' ? '../mobile/src/browserApi.js' : './src/browserApi.stub.js', import.meta.url)) } },
});
