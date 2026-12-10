// 职责：Vite 入口。dev 下 /mcp 与 /chat /tickets 转发到后端（8000），mock 模式则不打后端。
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/chat": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/tickets": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/mcp": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
});
