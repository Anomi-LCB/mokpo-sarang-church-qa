import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [tailwindcss()],
  esbuild: {
    jsx: 'automatic',
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:17865',
      '/downloads': 'http://127.0.0.1:17865',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules/react-dom/') || id.includes('node_modules/react/')) {
            return 'vendor-react';
          }
          if (id.includes('node_modules/lucide-react/')) {
            return 'vendor-icons';
          }
          if (
            id.includes('/components/studio/') ||
            id.includes('/StudioArtifactViewerModal') ||
            id.includes('/StudioCustomizeModal')
          ) {
            return 'studio-viewers';
          }
          if (id.includes('/components/admin/') || id.includes('/AdminModal')) {
            return 'admin-panel';
          }
          return undefined;
        },
      },
    },
  },
});
