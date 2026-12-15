import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
  ],
  server: {
    host: 'localhost',
    port: 5175,
    strictPort: true,
    proxy: {
      '/auth': 'http://127.0.0.1:8001',
      '/rag': {
        target: 'http://127.0.0.1:8001',
        changeOrigin: true,
        timeout: 600000,
      },
      '/documents': 'http://127.0.0.1:8001',
      '/knowledge': 'http://127.0.0.1:8001',
      '/health': 'http://127.0.0.1:8001',
      '/chat': 'http://127.0.0.1:8001',
      '/company': 'http://127.0.0.1:8001',
      '/audit': 'http://127.0.0.1:8001',
      '/export': 'http://127.0.0.1:8001',
      '/api': 'http://127.0.0.1:8001',
    },
  },
})
