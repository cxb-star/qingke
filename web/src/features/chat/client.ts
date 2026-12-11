// 职责：单例 API 客户端 + 401 可插拔重鉴权。
// live 模式：注入 refresher → 调后端 /dev/refresh-token（校验 secret）换新 token；
// mock 模式：不注入，走 onUnauthorized 手动兜底（Toast 提示）。
import { createApiClient, type ApiClient } from "../../api/client";
import { useSettings } from "../settings/settingsStore";
import { toast } from "../../components/ui/Toast";
import { TOKEN_STORAGE_KEY } from "../../api/adapters";
import { readDevSecret } from "../../api/hmac";
import { channelPrefix } from "../../api/adapters";
import type {
  KbListResult, KbSearchResult, KbStoreTarget, KbUploadResult,
} from "../../api/types";

function liveToken(): string {
  try {
    const t = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (t) return t;
  } catch { /* 忽略 */ }
  return "dev-hmac-secret:dev-key-id";
}

export const client: ApiClient = createApiClient({
  getChannel: () => useSettings.getState().channel,
  getToken: () => (useSettings.getState().backendMode === "live" ? liveToken() : undefined as unknown as string),
  onUnauthorized: async () => {
    useSettings.getState().setTokenValid(false);
    toast("鉴权失效，请重新登录", "error");
    return null; // mock 模式：手动兜底；live 模式由 refresher 接管
  },
  onRateLimited: (ms) => toast(`请求过快，${Math.round(ms / 1000)}s 后自动重试`, "warn"),
});

// 可插拔：live 模式下，401 自动调 /dev/refresh-token（校验 secret）换新 token
client.setTokenRefresher(async () => {
  if (useSettings.getState().backendMode !== "live") return null;
  const secret = readDevSecret();
  if (!secret) return null;
  try {
    const base = channelPrefix(useSettings.getState().channel);
    const res = await fetch(base + "/dev/refresh-token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ secret, tenant_id: "dev" }),
    });
    if (!res.ok) return null;
    const data = (await res.json()) as { token?: string };
    if (!data.token) return null;
    localStorage.setItem(TOKEN_STORAGE_KEY, data.token);
    useSettings.getState().setTokenValid(true);
    toast("已重新登录，继续请求", "success");
    return data.token;
  } catch {
    return null;
  }
});

// ── 知识库控制面板（/kb/*）─────────────────────────────────────
// /kb/upload 走 multipart，不走 client.request（JSON 通道）；鉴权用同一 HMAC token。

function kbToken(): string {
  try {
    const t = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (t) return t;
  } catch { /* 忽略 */ }
  return "dev-hmac-secret:dev-key-id";
}

export const kbClient = {
  async upload(files: File[], target: KbStoreTarget): Promise<KbUploadResult> {
    const fd = new FormData();
    for (const f of files) fd.append("files", f);
    const base = channelPrefix(useSettings.getState().channel);
    const token = kbToken();
    const res = await fetch(`${base}/kb/upload?store_target=${target}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: fd,
    });
    if (res.status === 401) { toast("鉴权失效，请重新登录", "error"); throw new Error("unauthorized"); }
    if (!res.ok) throw new Error(`upload failed (${res.status})`);
    return (await res.json()) as KbUploadResult;
  },

  async list(): Promise<KbListResult> {
    const base = channelPrefix(useSettings.getState().channel);
    const token = kbToken();
    const res = await fetch(`${base}/kb/list`, { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) throw new Error(`list failed (${res.status})`);
    return (await res.json()) as KbListResult;
  },

  async remove(docIds: string[]): Promise<{ ok: boolean; archived: number; files_removed: number }> {
    const base = channelPrefix(useSettings.getState().channel);
    const token = kbToken();
    const res = await fetch(`${base}/kb/delete`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ doc_ids: docIds }),
    });
    if (!res.ok) throw new Error(`delete failed (${res.status})`);
    return (await res.json()) as { ok: boolean; archived: number; files_removed: number };
  },

  async search(question: string, useLlmOpt: boolean, topK = 4): Promise<KbSearchResult> {
    const base = channelPrefix(useSettings.getState().channel);
    const token = kbToken();
    const res = await fetch(`${base}/kb/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ question, use_llm_opt: useLlmOpt, top_k: topK }),
    });
    if (!res.ok) throw new Error(`search failed (${res.status})`);
    return (await res.json()) as KbSearchResult;
  },
};

