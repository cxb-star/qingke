// 职责：所有接口类型集中定义。未由后端契约确认的字段集中在 adapters.ts 标注 ASSUMPTION，这里只放形状。
export interface ChatRequest {
  user_id: string;
  tenant_id?: string;
  session_id: string;
  question: string;
}

export interface ChatResponse {
  answer: string;
  sources: string[];
  confidence: number;
  ticket_no: string | null;
  need_human: boolean;
  marked_reference: boolean;
}

/** SSE 中间帧（契约确认）：chunk 分片 + done 标志；error 帧携带结构化错误码 */
export interface SseChunkEvent {
  chunk?: string;
  done?: boolean;
  confidence?: number;
  need_human?: boolean;
  sources?: string[];
  ticket_no?: string;
  /** 结构化错误码：unauthorized(401) / rate_limited(429) / server(5xx) / 其他 */
  error?: string;
  /** 429 退避时长（ms） */
  retry_after_ms?: number;
}

export interface TransitionRequest {
  ticket_no?: string;
  status: string;
  tenant_id?: string;
}

// ---- 工单（后端权威状态机：open → dispatched → resolved → closed，见 docs/SPEC.md §4.2）----
export type TicketStatus = "open" | "dispatched" | "resolved" | "closed";

export interface Ticket {
  ticket_no: string;
  status: TicketStatus;
  priority: "low" | "normal" | "high";
  created_at: string;
  updated_at?: string;
  session_id?: string;
  question?: string;
  owner?: string;
  team?: string;
  user_id?: string;
  /** 状态流转时间线（旧→新），来自 /admin/knowledge/tickets/{no} */
  history?: TicketHistoryEntry[];
}

export interface TicketHistoryEntry {
  status: TicketStatus | string;
  /** Unix 秒 */
  at: number;
}

export type Channel = "direct" | "mcp";

export type HealthStatus = "ok" | "slow" | "down";

// ---- 知识库控制面板（/kb/*）----

export type KbStoreTarget = "local" | "s3";

export interface KbUploadResult {
  accepted: { file: string; doc_id: string; chunks: number; chars: number; store_target: string }[];
  rejected: { file: string; reason: string }[];
  store_target: string;
}

export interface KbDoc {
  doc_id: string;
  archived: boolean;
  content_version: number;
  keyword: string;
  // /admin/knowledge/docs 返回 length；老 /kb/list 返回 chars
  length?: number;
  chars?: number;
  doc_type?: string;
  preview?: string;
}

export interface KbListResult {
  docs: KbDoc[];
  store_target: string;
}

export interface KbSearchHit {
  doc_id: string;
  text: string;
  score: number;
  via: string[];
  content_version: number;
}

export interface KbSearchResult {
  hits: KbSearchHit[];
  confidence: number;
  tiers_used: string[];
  llm_opt_applied: boolean;
  optimized_query?: string | null;
}
