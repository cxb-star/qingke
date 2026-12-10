# 倾客·前端 ↔ 后端 对接说明

## 现状
前端 `qingke/web` 与后端 `qingke/`（FastAPI + LangGraph，端口 8000）已**契约对齐 + 401 自愈闭环**，默认跑 mock（纯前端演示），可一键切 live（打真实后端）。

## 连接拓扑
```
浏览器 :5173 (vite dev)
  ├─ mock 模式（默认）：useSseChat / mocks 全走本地剧本，不碰后端
  └─ live 模式：
      /chat /tickets /mcp/* /dev/refresh-token  ──vite proxy──▶  127.0.0.1:8000 (uvicorn)
      SSE 走 fetch + ReadableStream（可带 Authorization 头）
```

## 鉴权契约（已对齐）
- 后端：`app/auth.py::create_auth_token`，HMAC-SHA256，凭证 = `base64url(payload).base64url(sig)`，密钥 `AUTH_SECRET`
- 前端：`src/api/hmac.ts::signToken` 用 Web Crypto 浏览器侧签发，字节级对齐

## 401 自愈（可插拔 + 后端开关）
1. live 模式 401 → `client.setTokenRefresher` 接管
2. 调 `POST /dev/refresh-token`（body 带 `secret`，后端校验与 `auth_secret` 一致才签，否则 403）
3. 拿到新 token 写 localStorage → 自动重发原请求
- 安全开关：`ALLOW_DEV_TOKEN`（生产默认 `false`）。关时端点 404；开时仍需校验 secret，防外人白嫖
- 可插拔：`client.setTokenRefresher(fn)`，mock 模式不注入 → 走 `onUnauthorized` 手动重登兜底

## 切 live 步骤
1. 起后端（开 dev token 开关）：
   ```powershell
   cd qingke
   $env:AUTH_SECRET="dev-test-secret-12345"; $env:ALLOW_DEV_TOKEN="true"
   python -m uvicorn app.main:app --port 8000
   ```
2. 开前端：`cd qingke/web && npm run dev`
3. 浏览器 `:5173` → 齿轮 → 后端模式切 **Live** → 粘贴 `dev-test-secret-12345` → 签发
4. 发消息 → 真实 SSE；工单走真实 `/tickets`；401 自动 refresh 自愈

## 已验证（QA 脚本）
- `qa/live_check.mjs`：前端签 token → `/mcp/health` 200 / `/chat/sse` 真分片 / `/tickets` 200
- `qa/reauth_flow.mjs`：坏 token→401 → `/dev/refresh-token`（对 secret）→ 新 token 重发 200；错 secret→403

## 生产部署
`deploy/nginx.conf`：静态 `web/dist` + `/chat|tickets|mcp|dev` 反代 8000。
**SSE 必须 `proxy_buffering off`**（否则流式被缓冲成一次性）。生产保持 `ALLOW_DEV_TOKEN=false`，`/dev/refresh-token` 不暴露；重鉴权改由宿主/网关签发。

## 已知边界
- live 401 依赖 `/dev/refresh-token`（dev/内网）；生产需宿主注入或独立 token 端点
- vite proxy 仅 dev；生产用 Nginx 同域
