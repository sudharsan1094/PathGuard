import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import { tanstackRouter } from "@tanstack/router-plugin/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const apiMode = process.env["PATHGUARD_FRONTEND_MODE"] === "api";
const operatorToken = process.env["PATHGUARD_API_TOKEN"];
const apiTarget = new URL(process.env["PATHGUARD_API_URL"] ?? "http://127.0.0.1:8765");
if (apiMode && !operatorToken) {
  throw new Error(
    "PATHGUARD_API_TOKEN must be set in the frontend server environment for API mode.",
  );
}
if (
  apiMode &&
  (apiTarget.protocol !== "http:" ||
    !["127.0.0.1", "localhost", "[::1]"].includes(apiTarget.hostname))
) {
  throw new Error("The API proxy must target a loopback HTTP address.");
}

export default defineConfig({
  plugins: [
    tanstackRouter({ target: "react", autoCodeSplitting: true }),
    react(),
    tailwindcss(),
    ...(apiMode
      ? [
          {
            name: "pathguard-local-api-boundary",
            configureServer(server: import("vite").ViteDevServer) {
              server.middlewares.use("/api", (req, res, next) => {
                const origin = req.headers.origin;
                if (
                  req.headers["sec-fetch-site"] === "cross-site" ||
                  (origin && origin !== `http://${req.headers.host}`)
                ) {
                  res.statusCode = 403;
                  res.end("Cross-origin API requests are forbidden.");
                  return;
                }
                next();
              });
            },
          },
        ]
      : []),
  ],
  define: { __PATHGUARD_DATA_MODE__: JSON.stringify(apiMode ? "api" : "demo_fixture") },
  ...(apiMode
    ? {
        server: {
          host: "127.0.0.1",
          proxy: {
            "/api": {
              target: apiTarget.origin,
              changeOrigin: false,
              rewrite: (path) => path.replace(/^\/api/, ""),
              configure(proxy) {
                proxy.on("proxyReq", (request) =>
                  request.setHeader("Authorization", `Bearer ${operatorToken}`),
                );
              },
            },
          },
        },
      }
    : {}),
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
});
