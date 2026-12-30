import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Collect tests from web/ only. A bare `vitest run` from the repo root also found
// spec files shipped inside the Python virtualenv (.venv, created by `uv sync`).
export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    include: ["web/**/*.{test,spec}.{ts,tsx}"],
    // App tests render the page and run the real solver, about 1.5 s for the slowest on an idle machine
    // and 6 s once on a busy one, past Vitest's 5 s default. This limit is for catching hangs, not speed.
    testTimeout: 15_000,
  },
});
