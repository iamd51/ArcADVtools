import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: {
    assetsDir: 'app-static',
    // The ELK layout engine (~1.4 MB) is its own lazily loaded chunk, fetched only when layout runs.
    chunkSizeWarningLimit: 1600,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.indexOf('node_modules') < 0) return undefined
          if (id.indexOf('elkjs') >= 0) return 'layout'
          if (id.indexOf('@tiptap') >= 0 || id.indexOf('prosemirror') >= 0) return 'editor'
          if (id.indexOf('@xyflow') >= 0 || id.indexOf('d3-') >= 0) return 'flow'
          if (id.indexOf('lucide-react') >= 0) return 'icons'
          if (id.indexOf('react') >= 0 || id.indexOf('scheduler') >= 0 || id.indexOf('zustand') >= 0) return 'react'
          return 'vendor'
        },
      },
    },
  },
  server: {
    host: '127.0.0.1',
    // The playthrough engine is shared with the offline HTML export and lives in backend/app.
    fs: { allow: ['..'] },
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/project-assets': 'http://127.0.0.1:8000',
      '/project-thumbnails': 'http://127.0.0.1:8000',
    },
  },
})
