import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 8007,
    // Vite blocks Host headers it doesn't recognize. Add tunnel / public
    // hostnames you reach the dev server through.
    allowedHosts: ["localhost", "127.0.0.1", "story.torilab.ai", ".torilab.ai"],
    proxy: {
      "/healthz": "http://localhost:8000",
      "/token": "http://localhost:8000",
    },
  },
});
