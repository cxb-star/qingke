// 职责：所有"契约未确认"假设的集中存放处。组件层禁止散落假设，一律经此适配。
import type { Channel, HealthStatus, SseChunkEvent, Ticket, TicketStatus } from "./types";

/**
 * ASSUMPTION: 后端 GET /tickets 只返回 list（契约未给出工单全字段）。
 * 前端按此形状做列表与详情，真实后端若字段不同，只改这里。
 */
/** 后端权威状态机（storage/ticket.py ↔ docs/SPEC.md §4.2），不得自行扩展。 */
export const TICKET_STATUSES: TicketStatus[] = ["open", "dispatched", "resolved", "closed"];

export const TICKET_STATUS_LABELS: Record<TicketStatus, string> = {
  open: "待处理",
  dispatched: "已派单",
  resolved: "已解决",
  closed: "已关闭",
};

/** 工单状态 → 语义色变量。四态固定，不做自由配色。 */
export const TICKET_STATUS_COLOR: Record<TicketStatus, string> = {
  open: "var(--hold)",
  dispatched: "var(--accent)",
  resolved: "var(--live)",
  closed: "var(--ink-3)",
};

/**
 * ASSUMPTION: 工单详情页 /mcp/health 返回 { status: "ok" | "slow" | "down" }。
 * 健康状态到 UI 语义色的映射集中在此。
 */
export function mapHealth(status: HealthStatus): "ok" | "warn" | "danger" {
  return status === "ok" ? "ok" : status === "slow" ? "warn" : "danger";
}

/**
 * ASSUMPTION: SSE 分片契约（chunk + done）已确认；
 * 收尾帧（done=true）携带 confidence/sources/need_human/ticket_no。
 * 若后端把元数据放在独立事件，在此归一化为 SseChunkEvent。
 */
export function normalizeSseEvent(raw: unknown): SseChunkEvent {
  if (typeof raw === "string") {
    try { return normalizeSseEvent(JSON.parse(raw)); } catch { return {}; }
  }
  const e = (raw ?? {}) as Record<string, unknown>;
  const out: SseChunkEvent = {};
  if (typeof e.chunk === "string") out.chunk = e.chunk;
  if (typeof e.done === "boolean") out.done = e.done;
  if (typeof e.confidence === "number") out.confidence = e.confidence;
  if (typeof e.need_human === "boolean") out.need_human = e.need_human;
  if (Array.isArray(e.sources)) out.sources = e.sources.filter((s): s is string => typeof s === "string");
  if (typeof e.ticket_no === "string") out.ticket_no = e.ticket_no;
  if (typeof e.error === "string") out.error = e.error;
  if (typeof e.retry_after_ms === "number") out.retry_after_ms = e.retry_after_ms;
  return out;
}

/** 通道前缀：direct → 根路径，mcp → /mcp 别名层（两者同结构） */
export function channelPrefix(channel: Channel): string {
  return channel === "mcp" ? "/mcp" : "";
}

/**
 * ASSUMPTION: HMAC token 的本地存放键。dev 环境从 localStorage 读固定样例串；
 * 生产走宿主注入或登录流，键名不变，只换值。
 */
export const TOKEN_STORAGE_KEY = "qingke.hmac_token";

export function sampleDevToken(): string {
  // ASSUMPTION: 开发期用一个可辨识的占位 HMAC 串，后端 mock / 本地 fakeredis 不校验具体值
  return "dev-hmac-secret:dev-key-id";
}
