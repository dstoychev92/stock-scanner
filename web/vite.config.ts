import { resolve } from "node:path"

import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vitest/config"

// Where `python -m stock_scanner.cli app` listens: [app] port in config/defaults.toml.
const API_URL = process.env.STOCK_SCANNER_API_URL ?? "http://127.0.0.1:8321"

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": resolve(import.meta.dirname, "src") } },
  server: { proxy: { "/api": API_URL } },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test/setup.ts"],
    restoreMocks: true,
    unstubGlobals: true,
  },
})
