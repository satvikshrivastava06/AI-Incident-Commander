import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 8012
  },
  build: {
    lib: {
      entry: 'src/widget-auto.jsx',
      name: 'ObservabilityWidget',
      fileName: 'widget',
      formats: ['iife']
    },
    rollupOptions: {
      external: [],
      output: {
        globals: {},
        // Ensure IIFE executes immediately
        format: 'iife'
      }
    }
  }
})
