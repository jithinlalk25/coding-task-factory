import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The built bundle is committed under the Python package, so judges need no Node.
export default defineConfig({
  plugins: [react()],
  base: "/",
  build: {
    outDir: "../src/task_factory/server/static",
    emptyOutDir: true,
    sourcemap: false,
    chunkSizeWarningLimit: 400,
  },
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8321", changeOrigin: false } },
  },
});
