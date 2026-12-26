import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8787',
      '/mcp/agent': 'http://localhost:8787',
      '/.well-known/oauth-protected-resource/mcp/agent': 'http://localhost:8787',
      '/static': 'http://localhost:8787',
      '/dashboards': 'http://localhost:8787'
    }
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true
  }
})
