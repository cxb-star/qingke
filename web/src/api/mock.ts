// 职责：本地 mock 层（不发网络请求）。七条剧本：正常流 / 低置信 / need_human / 401 / 慢网 / 断流 / 429。
// 无后端环境下保证可完整演示；切 mock 模式时 client 与 sse 均走这里。
// 401 / 429 剧本：返回"结构化错误帧"，上层 useSseChat 识别后走 client.ts 的重鉴权 / 退避逻辑（模拟真实语义）。
import { normalizeSseEvent, sampleDevToken, TICKET_STATUSES } from "./adapters";
import type { ChatRequest, HealthStatus, SseChunkEvent, Ticket } from "./types";

export type MockScenario = "normal" | "low_conf" | "need_human" | "auth_fail" | "slow" | "cut_off" | "rate_limit";

export interface MockOptions {
  scenario?: MockScenario;
  latencyMs?: number;
}

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));

// ---- 剧本数据 ----
const TICKETS: Ticket[] = [
  { ticket_no: "TK-2026-0001", status: "open", priority: "high", created_at: new Date().toISOString(), session_id: "s-1", question: "退款进度查询" },
  { ticket_no: "TK-2026-0002", status: "in_progress", priority: "normal", created_at: new Date().toISOString(), session_id: "s-2", question: "发票抬头修改" },
  { ticket_no: "TK-2026-0003", status: "resolved", priority: "low", created_at: new Date().toISOString(), session_id: "s-3", question: "密码重置" },
  { ticket_no: "TK-2026-0004", status: "open", priority: "high", created_at: new Date().toISOString(), session_id: "s-4", question: "退款异常，转人工跟进" },
];

export const mockListTickets = async (_o?: MockOptions): Promise<Ticket[]> => {
  await delay(300);
  return [...TICKETS];
};

export const mockTransitionTicket = async (no: string, status: string, _o?: MockOptions) => {
  await delay(200);
  if (status === "open") throw new Error("mock: 不允许回退到 open"); // 触发"失败回滚"剧本
  return { ok: true, ticket_no: no, status };
};

export const mockHealth = async (_o?: MockOptions): Promise<HealthStatus> => {
  await delay(100);
  return "ok";
};

/**
 * 流式剧本：按 chunk 逐片吐出，收尾帧带元数据；断流剧本不发收尾帧。
 * auth_fail / rate_limit 剧本：返回结构化错误帧（error 字段），上层据此走 401 重鉴权 / 429 退避。
 */
export async function mockSseStream(
  req: ChatRequest,
  onEvent: (ev: SseChunkEvent) => void,
  signal: AbortSignal,
  o: MockOptions = {},
): Promise<void> {
  const scenario = o.scenario ?? "normal";
  const step = o.latencyMs ?? (scenario === "slow" ? 1200 : 120);

  // 401 剧本：无凭证或 user 标记为 unauthorized → 收尾帧 error=unauthorized
  if (scenario === "auth_fail" || req.user_id === "unauthorized-user") {
    await delay(400);
    onEvent(normalizeSseEvent({ error: "unauthorized", done: true }) as SseChunkEvent);
    return;
  }
  // 429 剧本：收尾帧 error=rate_limited + retry_after_ms，上层走退避重试
  if (scenario === "rate_limit") {
    await delay(400);
    onEvent(normalizeSseEvent({ error: "rate_limited", retry_after_ms: 1500, done: true }) as SseChunkEvent);
    return;
  }
  // 低置信剧本：只有收尾帧（confidence < 0.6）
  if (scenario === "low_conf") {
    await delay(500);
    onEvent({ done: true, confidence: 0.45, need_human: false, sources: ["policy/faq.md#refund"] } as SseChunkEvent);
    return;
  }
  // 转人工剧本：收尾帧 need_human=true + ticket_no
  if (scenario === "need_human") {
    await delay(500);
    onEvent({ chunk: "", done: true, confidence: 0.21, need_human: true, sources: [], ticket_no: "TK-2026-0004" } as SseChunkEvent);
    return;
  }

  // normal / slow / cut_off：正文分片 + （cut_off 不发）收尾帧
  const meta = { done: true, confidence: 0.93, need_human: false, sources: ["policy/faq.md#refund", "kb/2026/order.md"] } as SseChunkEvent;
  const text = `关于「${req.question}」，我们的退款规则是：提交后 1-3 个工作日内原路退回。若超期未到账，请先核对收款账户信息是否一致。`;
  const chunkSize = 6;
  for (let i = 0; i < text.length; i += chunkSize) {
    if (signal.aborted) return;
    await delay(step);
    if (signal.aborted) return;
    onEvent({ chunk: text.slice(i, i + chunkSize), done: false });
  }
  if (scenario === "cut_off") return; // 断流：上层需自行兜底
  await delay(step / 2);
  if (signal.aborted) return;
  onEvent(meta);
}

export const mockToken = sampleDevToken;
export const ticketStatuses = TICKET_STATUSES;
