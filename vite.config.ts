import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The dev server runs no Worker. Answer 404 ("nothing published") rather than Vite's HTML fallback.
const noDevApi: Plugin = {
  name: "no-dev-api",
  apply: "serve",
  configureServer(server) {
    server.middlewares.use("/api", (_request, response) => {
      response.statusCode = 404;
      response.end("Not Found");
    });
  },
};

export default defineConfig({
  plugins: [noDevApi, react(), tailwindcss()],
  worker: { format: "es" },
  server: { allowedHosts: [".ts.net"] },
});
