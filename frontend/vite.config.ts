/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

function packageChunk(id: string) {
  const path = id.replace(/\\/g, "/");
  if (path.includes("/node_modules/zrender/")) return "vendor-zrender";
  if (/\/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler)\//.test(path)) {
    return "vendor-react";
  }
  if (/\/node_modules\/(@headlessui|framer-motion|motion-dom|motion-utils)\//.test(path)) {
    return "vendor-ui";
  }
  return undefined;
}

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    testTimeout: 15_000,
    maxWorkers: 4,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    // 只收 src 下测试, 避免 e2e/tests/*.spec.ts 被 vitest 误收集(那是 Playwright 的)
    include: ["src/**/*.{test,spec}.{ts,tsx}"],
    coverage: {
      provider: "v8",
      reporter: ["text", "lcov"],
      reportsDirectory: "coverage",
      // 报告模式（不上阈）：前端从零铺测试，先出数字再渐进收门槛
      thresholds: { statements: 0, branches: 0, functions: 0, lines: 0 },
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: packageChunk,
      },
    },
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    strictPort: true,
    proxy: {
      "/sapi/augment": {
        target: "http://10.253.50.113:8080",
        changeOrigin: true,
      },
      "/sapi": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  resolve: {
    alias: {
      "@": "/src",
    },
  },
});
