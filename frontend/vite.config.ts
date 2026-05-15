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
    // Raised from the 500 kB default — after manualChunks below the
    // main app chunk lands around 600-700 kB, so a 700 kB warning
    // floor catches genuine regressions without crying wolf on every
    // build. Drop back toward 500 only if/when we further split MDEditor
    // and the kanban dnd-kit usage behind their own lazy loaders.
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      output: {
        // Manual vendor chunking. Each group has long browser-cache
        // lifetime independent of the app code: react-vendor + i18n
        // change ~once per major library bump; md-editor + dnd-kit
        // change only on those specific dep upgrades. Splitting them
        // out means a typical app-code redeploy invalidates only the
        // main `index.js` chunk, not the long-stable vendor chunks.
        manualChunks: {
          'react-vendor': ['react', 'react-dom', 'react-router-dom'],
          'dnd-kit': ['@dnd-kit/core', '@dnd-kit/sortable'],
          'md-editor': ['@uiw/react-md-editor'],
          i18n: ['i18next', 'react-i18next', 'i18next-browser-languagedetector'],
        },
      },
    },
  },
})
