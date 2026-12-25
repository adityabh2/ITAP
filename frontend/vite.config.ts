import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.VITE_API_PROXY ?? "http://localhost:8000", changeOrigin: true } },
  },
  // The framework changes rarely: kept apart, browsers keep it across releases of the application itself.
  build: { rollupOptions: { output: { manualChunks: (id) => (/node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler|@remix-run|@tanstack)[\\/]/.test(id) ? "framework" : undefined) } } },
  test: { environment: "node", testTimeout: 15000 },
});
