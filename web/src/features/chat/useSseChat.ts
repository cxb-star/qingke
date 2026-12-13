// 职责：SSE 对话 hook。真实（openSseStream + client 注入 token）/ mock（mockSseStream）双轨，
// 逐片追加 AI 气泡、rAF 节流合并分片、处理 cancel / done / 断流 / 低置信 / need_human / 401 重鉴权 / 429 退避。
// 关键时序：done 帧先 flush 残余 chunk（text 落地）再写 meta，避免"meta 先于 text"导致收尾编排不入场。
import { useCallback, useEffect, useRef } from "react";
import { openSseStream } from "../../api/sse";
import { mockSseStream, type MockScenario } from "../../api/mock";
import { useSettings } from "../settings/settingsStore";
import { useChatStore, nextMsgId, type ChatMessage } from "./chatStore";
import { toast } from "../../components/ui/Toast";

export interface UseSseChatOptions {
  useMock?: boolean;
  mockScenario?: MockScenario;
}

interface StreamEvent {
  chunk?: string;
  done?: boolean;
  confidence?: number;
  need_human?: boolean;
  sources?: string[];
  ticket_no?: string;
  error?: string;
  retry_after_ms?: number;
  message?: string;
  missing?: { key: string; label: string; missing_env: string[]; hint: string; severity?: string }[];
}

function devToken(): string {
  try {
    const stored = localStorage.getItem("qingke.hmac_token");
    if (stored) return stored;
  } catch { /* 隐私模式 */ }
  return "dev-hmac-secret:dev-key-id";
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export function useSseChat(opts: UseSseChatOptions = {}) {
  const { useMock = true, mockScenario = "normal" } = opts;
  const abortRef = useRef<AbortController | null>(null);
  const pendingChunkRef = useRef<string>("");
  const rafRef = useRef<number>(0);
  const currentMsgId = useRef<string>("");

  const flushChunk = useCallback(() => {
    rafRef.current = 0;
    const chunk = pendingChunkRef.current;
    if (!chunk) return;
    pendingChunkRef.current = "";
    useChatStore.getState().appendChunk(currentMsgId.current, chunk);
  }, []);

  /** 401 / 429 结构化错误处理：重鉴权（一次）/ 退避重试（≤ 2 次），失败落"已中断"态 */
  const handleStructuredError = useCallback(
    async (aid: string, question: string, ev: StreamEvent, controller: AbortController): Promise<void> => {
      if (ev.error === "unauthorized") {
        // 重鉴权：模拟拉新 token（dev），切 normal 剧本重试（避免再次 401 死循环）
        if (unauthorizedRetried.current) return; // 只重试一次
        unauthorizedRetried.current = true;
        toast("鉴权失效，正在重新登录…", "warn");
        await sleep(800);
        try { localStorage.setItem("qingke.hmac_token", "dev-hmac-secret:dev-key-id-" + Date.now()); } catch { /* 隐私模式 */ }
        toast("已重新登录，自动重试", "info");
        if (useMock) {
          await mockSseStream(
            { user_id: useChatStore.getState().userId, session_id: useChatStore.getState().sessionId, question },
            (e) => onMockEvent(aid, e),
            controller.signal,
            { scenario: "normal" },
          );
        } else {
          await sseReal(aid, question, controller);
        }
        unauthorizedRetried.current = false;
        return;
      }
      if (ev.error === "rate_limited") {
        const wait = ev.retry_after_ms ?? 1500;
        toast(`请求过快，${Math.round(wait / 1000)}s 后自动重试`, "warn");
        await sleep(wait);
        if (useMock) {
          await mockSseStream(
            { user_id: useChatStore.getState().userId, session_id: useChatStore.getState().sessionId, question },
            (e) => onMockEvent(aid, e),
            controller.signal,
            { scenario: "normal" }, // 退避后切回正常剧本，避免再次 429 死循环
          );
        } else {
          await sseReal(aid, question, controller);
        }
        return;
      }
      // 其他错误 / 5xx：落"回答失败"态
      useChatStore.getState().updateMessage(aid, { meta: { streaming: false, failed: true } });
      useChatStore.getState().setStreaming(false);
    },
    [useMock, mockScenario],
  );

  const onMockEvent = (aid: string, ev: StreamEvent) => {
    if (ev.chunk !== undefined && ev.chunk.length > 0) {
      pendingChunkRef.current += ev.chunk;
      if (rafRef.current === 0) rafRef.current = requestAnimationFrame(flushChunk);
    }
    if (ev.done) {
      cancelAnimationFrame(rafRef.current);
      flushChunk();
      // 配置缺失（如未配 LLM）：明确提示补配置，不要伪装成"转人工"
      if (ev.error === "config_missing") {
        useChatStore.getState().updateMessage(aid, {
          meta: {
            streaming: false,
            failed: true,
            configError: { message: ev.message ?? "当前缺少模型或配置，无法生成回答。", missing: ev.missing },
          },
        });
        useChatStore.getState().setStreaming(false);
        abortRef.current = null;
        return;
      }
      // 结构化错误帧：走重鉴权 / 退避
      if (ev.error === "unauthorized" || ev.error === "rate_limited") {
        // 延迟处理，避免在同步流里阻塞
        setTimeout(() => {
          void handleStructuredError(aid, lastQuestionRef.current, ev, abortRef.current!);
        }, 0);
        return;
      }
      const meta: NonNullable<ChatMessage["meta"]> = {
        streaming: false,
        confidence: ev.confidence,
        need_human: ev.need_human,
        sources: ev.sources ?? [],
        ticket_no: ev.ticket_no,
        failed: !!ev.error,
        interrupted: false,
      };
      useChatStore.getState().updateMessage(aid, { meta });
      if (ev.need_human && ev.ticket_no) useChatStore.getState().setPendingTicket(ev.ticket_no);
      useChatStore.getState().setStreaming(false);
      abortRef.current = null;
    }
  };

  const lastQuestionRef = useRef("");
  const unauthorizedRetried = useRef(false);

  const sseReal = useCallback(
    async (aid: string, question: string, controller: AbortController): Promise<void> => {
      await openSseStream(
        // SSE 走根路径 /chat/sse（Vite proxy 转发 /chat/*），不受通道前缀影响
        "/chat/sse",
        { user_id: useChatStore.getState().userId, session_id: useChatStore.getState().sessionId, question },
        { Authorization: `Bearer ${devToken()}` },
        controller.signal,
        {
          onData: (line) => {
            try { onMockEvent(aid, JSON.parse(line) as StreamEvent); } catch { /* 非 JSON 帧忽略 */ }
          },
          onDone: (metaObj) => { onMockEvent(aid, (metaObj ?? {}) as StreamEvent); },
          onAborted: (reason) => {
            cancelAnimationFrame(rafRef.current);
            flushChunk();
            useChatStore.getState().updateMessage(aid, {
              meta: { streaming: false, interrupted: reason === "aborted", failed: reason === "network" },
            });
            useChatStore.getState().setStreaming(false);
            abortRef.current = null;
          },
        },
      );
    },
    [flushChunk],
  );

  const send = useCallback(
    async (question: string) => {
      if (!question.trim()) return;
      const state = useChatStore.getState();
      lastQuestionRef.current = question;
      state.addMessage({ id: nextMsgId(), role: "user", text: question });
      const aid = nextMsgId();
      currentMsgId.current = aid;
      useChatStore.getState().addMessage({ id: aid, role: "assistant", text: "", meta: { streaming: true } });
      useChatStore.getState().setStreaming(true);

      const controller = new AbortController();
      abortRef.current = controller;

      if (useMock) {
        await mockSseStream(
          { user_id: state.userId, session_id: state.sessionId, question },
          (ev) => onMockEvent(aid, ev),
          controller.signal,
          { scenario: mockScenario },
        );
      } else {
        await sseReal(aid, question, controller);
      }
    },
    [useMock, mockScenario, flushChunk],
  );

  const stop = useCallback(() => {
    abortRef.current?.abort();
    cancelAnimationFrame(rafRef.current);
    flushChunk();
    useChatStore.getState().updateMessage(currentMsgId.current, { meta: { streaming: false, interrupted: true } });
    useChatStore.getState().setStreaming(false);
    abortRef.current = null;
  }, [flushChunk]);

  const retry = useCallback(
    (msgId: string) => {
      const s = useChatStore.getState();
      const idx = s.messages.findIndex((m) => m.id === msgId);
      if (idx <= 0) return;
      const userMsg = s.messages[idx - 1];
      if (userMsg.role !== "user") return;
      // 重试：不动用户气泡，只重置 AI 气泡原地重流
      s.updateMessage(msgId, { text: "", meta: { streaming: true, interrupted: false, failed: false } });
      void send(userMsg.text);
    },
    [send],
  );

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      cancelAnimationFrame(rafRef.current);
    };
  }, []);

  return { send, stop, retry };
}
