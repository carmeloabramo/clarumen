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
    // Raised to 1100 to accommodate the md-editor chunk's accepted
    // ~1,062 kB ceiling. Setting the limit lower than the actual
    // ceiling silently fires every build for a known reason and trains
    // the team to ignore the warning — losing its regression-detection
    // value. Drop back toward 700 once md-editor is lazy-loaded with
    // its consuming pages (queued follow-up: JobDetail, CareerCoach,
    // StrategyLibrary, OfferDecisionView, PromotionCoachView).
    chunkSizeWarningLimit: 1100,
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
