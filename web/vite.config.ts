// 职责：Vite 入口。dev 下 /mcp、/chat、/tickets、/admin、/dev 转发到后端（8000），mock 模式则不打后端。
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 后端地址可覆盖：$env:BACKEND_PORT="8011"; npm run dev（默认 8000，与 README 启动命令一致）
const backend = `http://127.0.0.1:${process.env.BACKEND_PORT || "8000"}`;

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/chat": { target: backend, changeOrigin: true },
      "/tickets": { target: backend, changeOrigin: true },
      "/mcp": { target: backend, changeOrigin: true },
      "/admin": { target: backend, changeOrigin: true },
      "/dev": { target: backend, changeOrigin: true },
    },
  },
});
