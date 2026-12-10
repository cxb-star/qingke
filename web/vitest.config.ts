// 职责：Vitest 配置。jsdom 环境 + React 插件，覆盖 api/ 与 features/ 的纯逻辑单测。
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    globals: true,
  },
});
