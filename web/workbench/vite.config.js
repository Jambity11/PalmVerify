import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'

export default defineConfig(({ command }) => ({
  plugins: [react(), tailwind()],
  base: command === 'build' ? '/assets/workbench-build/' : '/',
  build: { outDir: '../workbench-build', emptyOutDir: true },
  server: {
    host: '127.0.0.1',
    fs: { allow: [fileURLToPath(new URL('..', import.meta.url))] },
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
      '/assets': 'http://127.0.0.1:8000',
      '/scan': 'http://127.0.0.1:8000',
      '/app.webmanifest': 'http://127.0.0.1:8000',
      '/models': 'http://127.0.0.1:8000',
      '/sw.js': 'http://127.0.0.1:8000',
    },
  },
}))
