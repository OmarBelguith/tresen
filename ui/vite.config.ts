import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The build is committed to tresen/web/app, so that running Tresen needs no Node.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "/web/app/",
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  build: {
    outDir: "../tresen/web/app", emptyOutDir: true, assetsInlineLimit: 0, license: { fileName: "licenses.md" }, chunkSizeWarningLimit: 900,
    rolldownOptions: { output: { entryFileNames: "app.js", chunkFileNames: "[name].js", assetFileNames: "[name][extname]" } },
  },
  server: { proxy: { "/api": "http://localhost:8000", "/chat": "http://localhost:8000", "/web/icon.svg": "http://localhost:8000" } },
});
