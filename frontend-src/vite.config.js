import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': `http://localhost:${process.env.BACKEND_PORT || 8000}`,
    },
  },
  build: {
    outDir: '../frontend',
    emptyOutDir: true,
  },
})
