import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/health": "http://localhost:8000",
      "/market-data": "http://localhost:8000",
      "/bonds": "http://localhost:8000",
      "/demand": "http://localhost:8000",
      "/analytics": "http://localhost:8000",
      "/benchmarks": "http://localhost:8000"
    }
  }
});
