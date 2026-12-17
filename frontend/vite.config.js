import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// dev server proxies /api to FastAPI; the production build is served by api.py
const API = process.env.VITE_API_PROXY || "http://localhost:10000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: API, changeOrigin: true } },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    chunkSizeWarningLimit: 900,
  },
});
