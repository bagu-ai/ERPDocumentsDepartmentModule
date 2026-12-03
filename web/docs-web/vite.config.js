import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const BACKEND = 'http://127.0.0.1:8069'

export default defineConfig({
  plugins: [vue()],
  base: '/qa_docs/static/docs-web/',
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  build: {
    outDir: fileURLToPath(new URL('../../addons/qa_docs/static/docs-web', import.meta.url)),
    emptyOutDir: true,
    assetsDir: 'assets',
    chunkSizeWarningLimit: 1200,
  },
  server: {
    port: 8080,
    strictPort: true,
    proxy: {
      '/api': { target: BACKEND, changeOrigin: false },
      '/web': { target: BACKEND, changeOrigin: false },
      '/qa_docs': { target: BACKEND, changeOrigin: false },
    },
  },
})
