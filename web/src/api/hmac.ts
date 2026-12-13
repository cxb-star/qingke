// 职责：浏览器侧 HMAC-SHA256 凭证签发，与后端 app/auth.py::create_auth_token 对齐。
// 契约：payload = JSON {"tenant_id"} → base64url → p64；sig = HMAC_SHA256(secret, p64) → base64url → s64；token = p64.s64。
// dev 环境：secret 来自 localStorage（由用户粘贴），tenant 默认 "dev"。
import { TOKEN_STORAGE_KEY } from "./adapters";

async function sha256Hmac(secret: string, data: string): Promise<ArrayBuffer> {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"],
  );
  return crypto.subtle.sign("HMAC", key, enc.encode(data));
}

function b64url(buf: ArrayBuffer): string {
  let s = "";
  const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** 签发 HMAC 凭证（与后端 create_auth_token 字节级一致）。 */
export async function signToken(secret: string, tenantId: string = "dev"): Promise<string> {
  const payload = JSON.stringify({ tenant_id: tenantId }, null, 0); // separators=(",",":") 紧凑
  const p64 = b64url(new TextEncoder().encode(payload).buffer as ArrayBuffer);
  const sig = await sha256Hmac(secret, p64);
  const s64 = b64url(sig);
  return `${p64}.${s64}`;
}

/** 读 dev secret（用户粘贴到 localStorage）；无则返回 null。 */
export function readDevSecret(): string | null {
  try {
    return localStorage.getItem("qingke.auth_secret") || null;
  } catch {
    return null;
  }
}

/**
 * 规范化用户粘贴的 secret：容忍整行 `.env` 拷贝过来的 `AUTH_SECRET=xxx`
 * 形态（含周边引号、export 前缀、行内注释），只留真正的值。
 * 后端校验的是原始值，多带 `AUTH_SECRET=` 会被判 403。
 */
export function normalizeSecret(raw: string): string {
  let s = (raw ?? "").trim();
  if (!s) return "";
  // export AUTH_SECRET=xxx / AUTH_SECRET = xxx
  s = s.replace(/^export\s+/i, "");
  const m = /^(?:AUTH_SECRET|SECRET)\s*=\s*(.*)$/is.exec(s);
  if (m) s = m[1];
  s = s.trim();
  // 去掉包裹引号（成对才去）
  if (s.length >= 2 && ((s.startsWith('"') && s.endsWith('"')) || (s.startsWith("'") && s.endsWith("'")))) {
    s = s.slice(1, -1);
  }
  return s.trim();
}

/** 存 dev secret。 */
export function writeDevSecret(secret: string) {
  try { localStorage.setItem("qingke.auth_secret", secret); } catch { /* 忽略 */ }
}

/** 签发并持久化 token（live 模式下 client 用）。 */
export async function ensureLiveToken(secret?: string): Promise<string | null> {
  const s = normalizeSecret(secret ?? readDevSecret() ?? "");
  if (!s) return null;
  const token = await signToken(s, "dev");
  try { localStorage.setItem(TOKEN_STORAGE_KEY, token); } catch { /* 忽略 */ }
  return token;
}
