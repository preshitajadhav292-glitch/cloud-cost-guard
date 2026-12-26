import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // The website and the API share one address. On the live site Netlify does this instead.
  server: { proxy: { '/api': process.env.API_ADDRESS ?? 'http://localhost:8000' } },
})
