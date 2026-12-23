import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Collect tests from web/ only. A bare `vitest run` from the repo root also found
// spec files shipped inside the Python virtualenv (.venv, created by `uv sync`).
export default defineConfig({
  plugins: [react()],
  test: { environment: "jsdom", include: ["web/**/*.{test,spec}.{ts,tsx}"] },
});
