import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Backend FastAPI działa na 127.0.0.1:8787 — w trybie dev Vite przekazuje do niego /api i /callback.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8787', '/callback': 'http://127.0.0.1:8787' },
  },
})
