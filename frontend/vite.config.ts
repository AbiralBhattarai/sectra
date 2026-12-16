import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In docker compose the API is reachable as http://api:8000; on the host, localhost.
const apiTarget = process.env.API_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // A Windows/macOS folder mounted into Docker sends no file events, so the dev server
    // never noticed edits; VITE_POLL=1 (set in compose) makes it poll instead.
    watch: process.env.VITE_POLL ? { usePolling: true, interval: 300 } : undefined,
    proxy: {
      "/api": { target: apiTarget, changeOrigin: true },
    },
  },
});
