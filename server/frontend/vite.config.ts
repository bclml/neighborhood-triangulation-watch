// Vite config for the dashboard.
// `npm run dev` serves on :5173 and proxies API + WebSocket calls to the
// FastAPI server on :8000, so run `uvicorn app.main:app` in /server too.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://localhost:8000",
      "/ws": { target: "ws://localhost:8000", ws: true },
      "/flash": "http://localhost:8000",
    },
  },
});
