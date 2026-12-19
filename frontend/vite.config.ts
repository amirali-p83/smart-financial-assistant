/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import path from 'node:path'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': path.resolve(__dirname, 'src') } },
  server: {
    port: 5173,
    // The browser only talks to the same origin; the dev server forwards /api to FastAPI.
    proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: false } },
  },
  preview: {
    port: 5173,
    strictPort: true,
    // Production-preview parity for E2E: same /api forward as the dev server.
    proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: false } },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    // Playwright specs (e2e/) run with their own runner, not vitest.
    exclude: ['e2e/**', 'node_modules/**', 'dist/**'],
  },
})
