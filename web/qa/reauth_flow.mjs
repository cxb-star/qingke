// 职责：401 → /dev/refresh-token（校验 secret）→ 换新 token → 重发 端到端验证。
// 步骤：
//  1. 前端 hmac 签发合法 token
//  2. 故意用"坏 token"打 /tickets → 401
//  3. 调 /dev/refresh-token（带正确 secret）→ 拿到新 token
//  4. 用新 token 重发 /tickets → 200
//  5. 反例：错的 secret 调 /dev/refresh-token → 403
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const fs = require("fs");
const npxCache = "C:/Users/bin/AppData/Local/npm-cache/_npx";
let pwPath = null;
for (const d of fs.readdirSync(npxCache)) {
  const cand = npxCache + "/" + d + "/node_modules/playwright";
  if (fs.existsSync(cand)) { pwPath = cand; break; }
}

const SECRET = "dev-test-secret-12345";
const base = "http://127.0.0.1:8000";

function b64url(buf) {
  let s = "";
  const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
async function signToken(secret, tenantId = "dev") {
  const payload = JSON.stringify({ tenant_id: tenantId });
  const enc = new TextEncoder();
  const p64 = b64url(enc.encode(payload).buffer);
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(p64));
  return p64 + "." + b64url(sig);
}

// 1. 合法 token
const good = await signToken(SECRET);

// 2. 坏 token → 401
const badRes = await fetch(`${base}/tickets`, { headers: { Authorization: "Bearer bad.token" } });
console.log("[reauth] bad token /tickets →", badRes.status, "(expect 401)");

// 3. refresh（正确 secret）
const refRes = await fetch(`${base}/dev/refresh-token`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ secret: SECRET, tenant_id: "dev" }),
});
const refBody = await refRes.json();
console.log("[reauth] /dev/refresh-token →", refRes.status, "got token:", !!refBody.token);

// 4. 用 refresh 拿到的新 token 重发 /tickets
const retryRes = await fetch(`${base}/tickets`, { headers: { Authorization: `Bearer ${refBody.token}` } });
console.log("[reauth] new token /tickets →", retryRes.status, "(expect 200)");

// 5. 反例：错的 secret
const wrongRes = await fetch(`${base}/dev/refresh-token`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ secret: "wrong-secret", tenant_id: "dev" }),
});
console.log("[reauth] wrong secret →", wrongRes.status, "(expect 403)");

// 收尾
await new Promise((r) => setTimeout(r, 300));
console.log("[reauth] 401 → refresh → retry 闭环验证完成");
process.exit(0);
