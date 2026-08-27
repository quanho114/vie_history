import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": "/src",
    },
  },
  server: {
    port: 12702,
    watch: {
      ignored: [
        "**/.venv/**",
        "**/venv/**",
        "**/__pycache__/**",
        "**/data/**",
        "**/.git/**",
        "**/evals/**",
        "**/scripts/**",
        "**/storage/**",
      ],
    },
    proxy: {
      "/api": {
        target: "http://localhost:12701",
        changeOrigin: true,
      },
    },
  },
})
