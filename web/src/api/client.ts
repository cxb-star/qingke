// 职责：统一 API 客户端。自动注入 HMAC token、错误码映射（401 重鉴权 / 429 退避重试 / 5xx 友好兜底）、通道切换。
// 401 重鉴权改为可插拔：setTokenRefresher(fn) 注入"换新 token"逻辑，默认 null = 手动重登兜底。
import { channelPrefix, sampleDevToken, TOKEN_STORAGE_KEY } from "./adapters";
import type { Channel, ChatRequest, ChatResponse, HealthStatus, Ticket, TicketHistoryEntry, TransitionRequest } from "./types";

export class ApiError extends Error {
  constructor(
    public code: "unauthorized" | "rate_limited" | "server" | "client" | "abort" | "network",
    message: string,
    public status?: number,
  ) { super(message); this.name = "ApiError"; }
}

export interface ApiClientOptions {
  getChannel?: () => Channel;
  getToken?: () => string;
  /** 401 时调用；返回新 token 则自动重试一次，返回 null/void 则走失败兜底。 */
  onUnauthorized?: () => Promise<string | null> | void;
  onRateLimited?: (delayMs: number) => void;
  fetchImpl?: typeof fetch;
  backoffRetries?: number;
}

const defaultGetToken = () => {
  try {
    const stored = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (stored) return stored;
  } catch { /* 隐私模式 */ }
  return sampleDevToken();
};

function parseRetryAfter(res: Response, fallbackMs: number): number {
  const raw = res.headers.get("Retry-After");
  if (!raw) return fallbackMs;
  const secs = Number(raw);
  if (!Number.isNaN(secs)) return secs * 1000;
  const date = new Date(raw).getTime();
  return Math.max(0, date - Date.now());
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export function createApiClient(opts: ApiClientOptions = {}) {
  const fetchImpl = opts.fetchImpl ?? fetch;
  const getToken = opts.getToken ?? defaultGetToken;
  const backoffRetries = opts.backoffRetries ?? 2;
  const prefix = () => channelPrefix(opts.getChannel?.() ?? "direct");

  // 可插拔 refresher：模块级，由外部 setTokenRefresher 注入；null = 手动兜底
  let refresher: (() => Promise<string | null>) | null = null;

  /** root: true 时不走通道前缀，直接用根路径（/admin/* 在根下，不在 /mcp 别名层里）。 */
  async function request<T>(method: "GET" | "POST", path: string, body?: unknown, root = false): Promise<T> {
    let attempt = 0;
    let currentToken = getToken();
    for (;;) {
      attempt++;
      const url = root ? path : prefix() + path;
      const res = await fetchImpl(url, {
        method,
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${currentToken}` },
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });

      if (res.status === 401) {
        if (attempt <= 1) {
          // 优先走可插拔 refresher；否则退回 opts.onUnauthorized（手动兜底）
          const newToken = refresher ? await refresher() : await opts.onUnauthorized?.();
          if (typeof newToken === "string" && newToken) {
            try { localStorage.setItem(TOKEN_STORAGE_KEY, newToken); } catch { /* 忽略 */ }
            currentToken = newToken;
            continue;
          }
        }
        throw new ApiError("unauthorized", "鉴权失效，需要重新登录", 401);
      }

      if (res.status === 429 && attempt <= backoffRetries) {
        const delayMs = parseRetryAfter(res, 1500 * attempt);
        opts.onRateLimited?.(delayMs);
        await sleep(delayMs);
        continue;
      }
      if (res.status === 429) {
        throw new ApiError("rate_limited", "请求过于频繁，请稍后再试", 429);
      }
      if (res.status >= 500) {
        throw new ApiError("server", "服务暂时不可用，请稍后重试", res.status);
      }
      if (!res.ok) {
        throw new ApiError("client", `请求失败（${res.status}）`, res.status);
      }
      return (await res.json()) as T;
    }
  }

  return {
    request,
    chat: (req: ChatRequest) => request<ChatResponse>("POST", "/chat", req),
    listTickets: (status = "open") =>
      request<{ tickets: Ticket[] }>("GET", `/tickets?status=${encodeURIComponent(status)}`).then((r) => r.tickets),
    getTicket: (ticket_no: string) =>
      request<Ticket & { history?: TicketHistoryEntry[] }>("GET", `/tickets/${encodeURIComponent(ticket_no)}`),
    transitionTicket: (ticket_no: string, req: TransitionRequest) =>
      request<{ ok: boolean; ticket_no: string; status: string }>("POST", `/tickets/${ticket_no}`, req),
    /** 健康检查走固定 /mcp/health（Vite proxy 转发 /mcp/*），不受通道前缀影响。 */
    health: () => fetchImpl("/mcp/health", {
      method: "GET",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
    }).then((r) => {
      if (!r.ok) throw new ApiError("client", `健康检查失败（${r.status}）`, r.status);
      return r.json() as Promise<{ status: HealthStatus }>;
    }),
    /** 注入"换新 token"逻辑（如调 /dev/refresh-token）；传 null 移除。 */
    setTokenRefresher: (fn: (() => Promise<string | null>) | null) => { refresher = fn; },
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;
