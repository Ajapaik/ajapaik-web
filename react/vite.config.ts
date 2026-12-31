/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type ProxyOptions } from "vite";

const IIIF_IMAGE_PATH = /^\/iiif\/3\/(\d+)\/full\/(?:max|!(\d+),\d+)\/0\/default\.jpg/;

// Without a local IIIF server (Cantaloupe), IIIF image requests are served by Django's legacy thumbnails.
function toLegacyThumbnailPath(path: string): string {
  const match = IIIF_IMAGE_PATH.exec(path);
  if (!match) {
    return path;
  }
  const [, photoId, size] = match;
  return `/photo-thumb/${photoId}/${size && Number(size) <= 400 ? 400 : 1024}/`;
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "AJAPAIK_");
  const backend = env.AJAPAIK_BACKEND_URL || "http://localhost:8000";
  const iiifServer = env.AJAPAIK_IIIF_URL;
  // Keep the browser's Host header, so Django sees the same origin as the browser (sessions, CSRF).
  const toBackend: ProxyOptions = { target: backend };
  const proxy: Record<string, ProxyOptions> = {
    "/api": toBackend,
    // Django admin, linked from album details for superusers.
    "/admin": toBackend,
    "/media": toBackend,
    "/photo-thumb": toBackend,
    "/iiif": iiifServer
      ? { target: iiifServer, changeOrigin: true }
      : { ...toBackend, rewrite: toLegacyThumbnailPath },
  };

  return {
    plugins: [react()],
    css: {
      preprocessorOptions: {
        // Bootstrap 5.3 uses Sass features deprecated in Sass 1.x (removed in 2.x, hence Sass ^1).
        scss: { quietDeps: true },
      },
    },
    server: { port: 5173, strictPort: true, proxy },
    preview: { port: 4173, strictPort: true, proxy },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/test/setup.ts"],
    },
  };
});
