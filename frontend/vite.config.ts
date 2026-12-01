import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Flask serves the production build at /studio (static/studio/).
// In development, run Flask with AIKINZ_DEV=1 (allows this dev origin) and
// `npm run dev`; API, Socket.IO and login pages are proxied to Flask.
const FLASK = 'http://127.0.0.1:5000'

export default defineConfig({
  base: '/studio/',
  plugins: [react()],
  build: {
    outDir: '../static/studio',
    emptyOutDir: true,
    sourcemap: false,
    chunkSizeWarningLimit: 700,
  },
  server: {
    host: 'localhost',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: FLASK, changeOrigin: true },
      '/socket.io': { target: FLASK, changeOrigin: true, ws: true },
      '/login': { target: FLASK, changeOrigin: true },
      '/logout': { target: FLASK, changeOrigin: true },
      '/register': { target: FLASK, changeOrigin: true },
      '/static': { target: FLASK, changeOrigin: true },
    },
  },
})
