// 职责：对话主页。消息列表 + 自动滚动 + 输入区。
// 全局壳层（GlobalShell）提供顶栏 / 健康胶囊 / Tab；本页只管内容。
// 共享元素转场：HumanCard "查看工单" → sessionStorage + setPendingTicket + 跳 #tickets。
import { AnimatePresence, motion } from "framer-motion";
import { client } from "./client";
import { useEffect, useRef, useState } from "react";
import { useChatStore } from "./chatStore";
import { useSseChat } from "./useSseChat";
import { ChatInput } from "./ChatInput";
import { MessageBubble } from "./MessageBubble";
import { GlobalShell } from "../../components/GlobalShell";
import { NetworkBanner } from "./NetworkBanner";
import { toast } from "../../components/ui/Toast";
import { springs, isReducedMotion } from "../../motion/tokens";
import { useSettings } from "../settings/settingsStore";

const VALID_SCENARIOS = ["normal", "low_conf", "need_human", "auth_fail", "rate_limit", "slow", "cut_off"];
const PENDING_KEY = "qingke.pending_ticket";

export function ChatPage() {
  const messages = useChatStore((s) => s.messages);
  const streaming = useChatStore((s) => s.streaming);
  const setPendingTicket = useChatStore((s) => s.setPendingTicket);
  const clearChat = useChatStore((s) => s.clear);
  const storeScenario = useSettings((s) => s.scenario);
  const scenarioParam = new URLSearchParams(location.search).get("scenario");
  const scenario = (VALID_SCENARIOS.includes(scenarioParam ?? "") ? scenarioParam : storeScenario) as
    | "normal" | "slow" | "need_human" | "low_conf" | "auth_fail" | "cut_off";
  const backendMode = useSettings((s) => s.backendMode);
  const { send, stop, retry } = useSseChat({ useMock: backendMode === "mock", mockScenario: scenario });

  const scrollRef = useRef<HTMLDivElement>(null);
  const [atBottom, setAtBottom] = useState(true);
  const reduced = isReducedMotion();

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !atBottom) return;
    el.scrollTo({ top: el.scrollHeight, behavior: reduced ? "auto" : "smooth" });
  }, [messages, atBottom, reduced]);

  const onScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    setAtBottom(dist < 40);
  };

  const openTicket = (no: string) => {
    setPendingTicket(no);
    try { sessionStorage.setItem(PENDING_KEY, no); } catch { /* 隐私模式忽略 */ }
    location.hash = "#tickets";
  };

  const showBackBtn = !atBottom && messages.length > 0;
  const [netErr, setNetErr] = useState<string | null>(null);

  return (
    <GlobalShell
      title="倾客 · 客服对话"
      activeTab="chat"
      onTab={(t) => { location.hash = t === "tickets" ? "#tickets" : "#chat"; }}
      headerAction={
        messages.length > 0 ? (
          <motion.button
            type="button"
            onClick={() => { clearChat(); toast("已清空对话", "success"); }}
            className="rounded-full p-1.5 text-[var(--text-2)] hover:bg-[var(--surface-2)]"
            whileTap={{ scale: 0.9, transition: { type: "spring", stiffness: 420, damping: 32 } }}
            aria-label="清空对话"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
              <path d="M4 4l8 8M12 4l-8 8" />
            </svg>
          </motion.button>
        ) : null
      }
    >
      <div className="relative flex h-full flex-col">
        <NetworkBanner
          externalError={netErr}
          onRetry={() => { setNetErr(null); }}
          onDismiss={() => { setNetErr(null); }}
        />
        <div ref={scrollRef} onScroll={onScroll} className="flex-1 overflow-y-auto px-3 py-4">
          <div className="mx-auto max-w-3xl space-y-4 pb-4">
            {messages.length === 0 && (
              <div className="flex flex-col items-center gap-2 py-16 text-center">
                <div className="text-3xl text-[var(--text-2)]">💬</div>
                <p className="text-sm text-[var(--text-2)]">开始提问，试试"我的退款到哪了？"</p>
                <p className="text-[11px] text-[var(--text-2)]">当前模式：{backendMode === "mock" ? "mock" : "live"} · 剧本：{scenario}</p>
              </div>
            )}
            <AnimatePresence>
              {messages.map((m) => (
                <MessageBubble key={m.id} msg={m} onRetry={retry} onOpenTicket={openTicket} />
              ))}
            </AnimatePresence>
          </div>
        </div>

        <AnimatePresence>
          {showBackBtn && (
            <motion.button
              type="button"
              initial={reduced ? { opacity: 0 } : { opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduced ? { opacity: 0 } : { opacity: 0, y: 12 }}
              transition={{ type: "spring", ...springs.snappy }}
              onClick={() => {
                scrollRef.current?.scrollTo({ top: 1e9, behavior: reduced ? "auto" : "smooth" });
              }}
              className="absolute bottom-24 right-5 z-10 flex h-9 w-9 items-center justify-center rounded-full
                bg-[var(--surface)] shadow-[var(--shadow-2)] ring-1 ring-[var(--border)]"
              aria-label="回到底部"
            >
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="var(--text)" strokeWidth="2" strokeLinecap="round">
                <path d="M7 3v8M3 7l4 4 4-4" />
              </svg>
            </motion.button>
          )}
        </AnimatePresence>

        <div className="shrink-0 border-t border-[var(--border)] bg-[var(--surface)] p-3 pb-16 md:pb-3">
          <div className="mx-auto max-w-3xl">
            <ChatInput onSend={send} onStop={stop} streaming={streaming} />
            <p className="mt-1.5 px-2 text-[11px] text-[var(--text-2)]">
              Enter 发送 · Shift+Enter 换行 · 流式中可点停止方块中断
            </p>
          </div>
        </div>
      </div>
    </GlobalShell>
  );
}
