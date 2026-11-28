import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In development, proxy API calls to the backend on :8000.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/metrics': 'http://localhost:8000',
    },
  },
})
