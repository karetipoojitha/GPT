import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Forward /api/* to FastAPI so the browser sees one origin in development.
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})
