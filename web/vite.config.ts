import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const BACKEND = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/health': BACKEND,
      '/documents': BACKEND,
      '/kb': BACKEND,
      '/rules': BACKEND,
      '/ask': BACKEND,
      '/whatif': BACKEND,
      '/explain': BACKEND,
      '/requirement': BACKEND,
      '/consistency': BACKEND,
      '/extraction': BACKEND,
      '/review': BACKEND,
      '/eval': BACKEND,
      '/settings': BACKEND,
    },
  },
})
