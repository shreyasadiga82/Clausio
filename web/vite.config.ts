import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

function apiProxyTarget(target: string) {
  return {
    target,
    changeOrigin: true,
    bypass(req: { method?: string; url?: string; headers: { accept?: string } }) {
      // Never intercept OAuth browser redirects or SSE stream; bypass SPA HTML reloads for UI routes
      if (req.url?.startsWith('/auth/oauth/') || req.url?.startsWith('/events/')) {
        return undefined
      }
      if (
        req.method === 'GET' &&
        req.headers.accept?.includes('text/html') &&
        !req.url?.includes('report-pack.zip')
      ) {
        return '/index.html'
      }
      return undefined
    },
  }
}

const PROXY_PATHS = [
  '/health',
  '/auth',
  '/admin',
  '/events',
  '/history',
  '/documents',
  '/kb',
  '/rules',
  '/ask',
  '/whatif',
  '/explain',
  '/requirement',
  '/consistency',
  '/extraction',
  '/review',
  '/eval',
  '/settings',
  '/activity',
  '/workspace',
]

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '')
  const backend = env.VITE_API_TARGET || 'http://127.0.0.1:8000'
  const proxy = Object.fromEntries(PROXY_PATHS.map((p) => [p, apiProxyTarget(backend)]))
  return {
    plugins: [react(), tailwindcss()],
    server: {
      port: 5173,
      proxy,
    },
    preview: {
      port: 5173,
      proxy,
    },
  }
})
