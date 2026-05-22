import path from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
  build: {
    outDir: 'dist',
    // Held at 1100 for the main index chunk, which sits ~1.3 MB pending
    // route-level code splitting. Lower limits would silently fire every
    // build for a known reason and train the team to ignore the warning.
    chunkSizeWarningLimit: 1100,
    rollupOptions: {
      output: {
        // Manual vendor chunking. Each group has long browser-cache
        // lifetime independent of the app code: react-vendor + i18n
        // change ~once per major library bump; dnd-kit changes only on
        // that specific dep upgrade. Splitting them out means a typical
        // app-code redeploy invalidates only the main `index.js` chunk,
        // not the long-stable vendor chunks.
        manualChunks: {
          'react-vendor': ['react', 'react-dom', 'react-router-dom'],
          'dnd-kit': ['@dnd-kit/core', '@dnd-kit/sortable'],
          i18n: ['i18next', 'react-i18next', 'i18next-browser-languagedetector'],
        },
      },
    },
  },
})
