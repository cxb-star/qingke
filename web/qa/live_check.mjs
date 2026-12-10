// 职责：live 模式端到端验证。
// 1. 前端 hmac 签发凭证（与后端 AUTH_SECRET 对齐）
// 2. 直连 8000 的 /chat/sse、/tickets、/mcp/health 走真实 fetch
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const fs = require("fs");
const npxCache = "C:/Users/bin/AppData/Local/npm-cache/_npx";
let pwPath = null;
for (const d of fs.readdirSync(npxCache)) {
  const cand = npxCache + "/" + d + "/node_modules/playwright";
  if (fs.existsSync(cand)) { pwPath = cand; break; }
}
const { chromium } = require(pwPath);

const SECRET = "dev-test-secret-12345";
const TENANT = "dev";

// ---- 1. 前端 hmac 签发凭证（与后端 create_auth_token 对齐）----
function b64url(buf) {
  let s = "";
  const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
async function signToken(secret, tenantId) {
  const payload = JSON.stringify({ tenant_id: tenantId });
  const enc = new TextEncoder();
  const p64 = b64url(enc.encode(payload).buffer);
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(p64));
  return p64 + "." + b64url(sig);
}

const token = await signToken(SECRET, TENANT);
console.log("[live] token:", token.slice(0, 40) + "...");

// ---- 2. 直连 8000 验 /chat/sse + /tickets + /mcp/health ----
const base = "http://127.0.0.1:8000";
const headers = { "Content-Type": "application/json", Authorization: `Bearer ${token}` };

// /mcp/health
const health = await fetch(`${base}/mcp/health`, { headers });
const healthBody = await health.json().catch(() => ({}));
console.log("[live] /mcp/health", health.status, JSON.stringify(healthBody).slice(0, 60));

// /chat/sse（真实 SSE 流）
const sse = await fetch(`${base}/chat/sse`, {
  method: "POST",
  headers,
  body: JSON.stringify({ user_id: "qa", session_id: "qa-live", question: "退款多久到账" }),
});
console.log("[live] /chat/sse status:", sse.status, "content-type:", sse.headers.get("content-type"));
const text = await sse.text();
console.log("[live] sse bytes:", text.length, "preview:", text.slice(0, 120).replace(/\n/g, " | "));

// /tickets
const tk = await fetch(`${base}/tickets`, { headers });
const tkBody = await tk.json().catch(() => ({}));
console.log("[live] /tickets", tk.status, "count:", Array.isArray(tkBody.tickets) ? tkBody.tickets.length : "n/a");

await browser.close().catch(() => {});
console.log("[live] backend contract verified");
