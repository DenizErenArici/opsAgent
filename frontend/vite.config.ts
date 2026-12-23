/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Panel FastAPI'de /app altında sunulur (app/web/spa.py). Geliştirmede Vite 5173'te çalışır ve
// API + giriş sayfalarını 8010'daki uvicorn'a aktarır: tarayıcı için tek köken, çerez ve CSRF aynı.
const backend = 'http://127.0.0.1:8010'

export default defineConfig({
  base: '/app/',
  plugins: [react(), tailwindcss()],
  // İki sayfa: panel (index.html → /app) ve tanıtım (landing.html → /, app/web/spa.py).
  build: { rollupOptions: { input: { app: 'index.html', landing: 'landing.html' } } },
  server: {
    proxy: {
      '/api': backend,
      '/login': backend,
      '/logout': backend,
      '/select-tenant': backend,
      '/static': backend,
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
  },
})
