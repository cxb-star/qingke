// 职责：对话页轻量全局状态（Zustand）。消息列表、流式标志、当前 session、pendingTicket（用于共享元素跳工单）。
// 受控：组件只读 store，写操作经 action。
import { create } from "zustand";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  meta?: {
    confidence?: number;
    need_human?: boolean;
    sources?: string[];
    ticket_no?: string;
    streaming?: boolean;
    interrupted?: boolean;
    failed?: boolean;
    /** 缺少模型/配置等系统性错误（如未配 LLM）：直接展示可执行的修复提示 */
    configError?: { message: string; missing?: { key: string; label: string; missing_env: string[]; hint: string }[] };
  };
}

interface ChatState {
  messages: ChatMessage[];
  streaming: boolean;
  sessionId: string;
  userId: string;
  pendingTicket: string | null;
  addMessage: (msg: ChatMessage) => void;
  updateMessage: (id: string, patch: { text?: string; meta?: Partial<NonNullable<ChatMessage["meta"]>> }) => void;
  appendChunk: (id: string, chunk: string) => void;
  setStreaming: (v: boolean) => void;
  setPendingTicket: (no: string | null) => void;
  clear: () => void;
}

let msgId = 0;
export const nextMsgId = () => `m-${++msgId}`;

export const useChatStore = create<ChatState>((set) => ({
  messages: [],
  streaming: false,
  sessionId: "s-" + Date.now(),
  userId: "dev-user",
  pendingTicket: null,
  addMessage: (m) => set((s) => ({ messages: [...s.messages, m] })),
  updateMessage: (id, patch) =>
    set((s) => ({
      messages: s.messages.map((m) => {
        if (m.id !== id) return m;
        return {
          ...m,
          text: patch.text !== undefined ? patch.text : m.text,
          meta: patch.meta ? { ...m.meta, ...patch.meta } : m.meta,
        };
      }),
    })),
  appendChunk: (id, chunk) =>
    set((s) => ({
      messages: s.messages.map((m) => (m.id === id ? { ...m, text: m.text + chunk } : m)),
    })),
  setStreaming: (v) => set({ streaming: v }),
  setPendingTicket: (no) => set({ pendingTicket: no }),
  clear: () => set({ messages: [], streaming: false, pendingTicket: null }),
}));
