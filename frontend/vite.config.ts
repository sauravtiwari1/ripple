import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The browser only ever talks to /api on its own origin; Vite forwards it to FastAPI,
// so session cookies stay same-origin in dev and preview alike.
const api = {
  "/api": {
    target: process.env.BACKEND_URL || "http://127.0.0.1:8000",
    changeOrigin: false,
  },
};

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL(".", import.meta.url)) } },
  server: { host: "127.0.0.1", port: 3000, strictPort: true, proxy: api },
  preview: { host: "127.0.0.1", port: 3000, strictPort: true, proxy: api },
});
