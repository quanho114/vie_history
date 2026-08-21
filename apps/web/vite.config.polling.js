import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"

// Fallback config for hosts where inotify watchers are exhausted (ENOSPC):
// uses stat polling instead of fs.watch.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": "/src",
    },
  },
  server: {
    port: 12712,
    proxy: {
      "/api": {
        target: "http://localhost:12711",
        changeOrigin: true,
      },
    },
    watch: {
      usePolling: true,
      interval: 1000,
    },
  },
})
