import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The console is served by the FastAPI app at app.<domain>, which also proxies
// /api/auth to Neon Auth and projects every capability at /<name>. In dev we
// point both at a locally running backend so the browser only ever talks to one
// origin — the same shape as production, so first-party cookies behave the same.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/run_metric": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/capture_healthcheck": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/get_continuous_optimization_status": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  build: { outDir: "dist", sourcemap: true },
});
