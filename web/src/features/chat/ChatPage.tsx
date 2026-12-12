// 对话页：单列可读流。空态给出三条真实可点的示例问题，而不是空白的欢迎语。
// 消息流 / 输入区 / 回到底部 / 断网横幅保持不变的行为语义。
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { useChatStore } from "./chatStore";
import { useSseChat } from "./useSseChat";
import { ChatInput } from "./ChatInput";
import { MessageBubble } from "./MessageBubble";
import { GlobalShell } from "../../components/GlobalShell";
import { NetworkBanner } from "./NetworkBanner";
import { toast } from "../../components/ui/Toast";
import { isReducedMotion, durations, easing } from "../../motion/tokens";
import { useSettings } from "../settings/settingsStore";
import { IconArrowDown, IconClose, IconChevronRight } from "../../components/icons";

const VALID_SCENARIOS = ["normal", "low_conf", "need_human", "auth_fail", "rate_limit", "slow", "cut_off"];
const PENDING_KEY = "qingke.pending_ticket";

const EXAMPLES = [
  { q: "我的退款多久能到账？", tag: "退款" },
  { q: "订单 12345 可以退货吗？", tag: "售后" },
  { q: "你们的保修政策是怎样的？", tag: "政策" },
];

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
  const [netErr, setNetErr] = useState<string | null>(null);
  const reduced = isReducedMotion();

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !atBottom) return;
    el.scrollTo({ top: el.scrollHeight, behavior: reduced ? "auto" : "smooth" });
  }, [messages, atBottom, reduced]);

  const onScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    setAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < 48);
  };

  const openTicket = (no: string) => {
    setPendingTicket(no);
    try { sessionStorage.setItem(PENDING_KEY, no); } catch { /* 隐私模式 */ }
    location.hash = "#tickets";
  };

  const showBack = !atBottom && messages.length > 0;

  return (
    <GlobalShell
      title="对话"
      activeTab="chat"
      onTab={(t) => { location.hash = `#${t}`; }}
      footerNote={
        <span>
          <span className="mono">{backendMode === "live" ? "LIVE" : "MOCK"}</span>
          {backendMode === "mock" && <span className="ml-1">· 剧本 {scenario}</span>}
        </span>
      }
      headerAction={
        messages.length > 0 ? (
          <button
            type="button"
            onClick={() => { clearChat(); toast("已清空本会话", "success"); }}
            className="inline-flex h-7 items-center gap-1 rounded-[6px] border border-[var(--seam)] px-2 text-[11px] text-[var(--ink-2)] transition-colors hover:border-[var(--seam-strong)] hover:text-[var(--ink)]"
          >
            <IconClose size={12} /> 清空会话
          </button>
        ) : null
      }
    >
      <div className="relative flex h-full flex-col">
        <NetworkBanner
          externalError={netErr}
          onRetry={() => setNetErr(null)}
          onDismiss={() => setNetErr(null)}
        />

        <div ref={scrollRef} onScroll={onScroll} className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-[760px] px-4 pb-6 pt-5 md:px-6">
            {messages.length === 0 ? (
              <motion.div
                initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: durations.base / 1000, ease: easing }}
                className="pt-10 md:pt-16"
              >
                <h2 className="text-[22px] font-semibold leading-snug tracking-[0.01em] text-[var(--ink)]">
                  今天从哪条开始？
                </h2>
                <p className="mt-1.5 text-[13px] text-[var(--ink-2)]">
                  回答都会标注知识库出处与置信度；置信度不足时由人工接手。
                </p>
                <div className="mt-6 border-t border-[var(--seam)]">
                  {EXAMPLES.map((ex, i) => (
                    <motion.button
                      key={ex.q}
                      type="button"
                      onClick={() => send(ex.q)}
                      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: 0.08 * i, duration: durations.base / 1000, ease: easing }}
                      className="group flex w-full items-center gap-3 border-b border-[var(--seam)] px-0.5 py-3 text-left transition-colors hover:bg-[var(--raised)]"
                    >
                      <span className="mono w-8 shrink-0 text-[10px] text-[var(--ink-3)]">{ex.tag}</span>
                      <span className="flex-1 text-[13.5px] text-[var(--ink)]">{ex.q}</span>
                      <IconChevronRight
                        size={14}
                        className="shrink-0 text-[var(--ink-3)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--accent)]"
                      />
                    </motion.button>
                  ))}
                </div>
              </motion.div>
            ) : (
              <div className="space-y-6">
                <AnimatePresence initial={false}>
                  {messages.map((m) => (
                    <MessageBubble key={m.id} msg={m} onRetry={retry} onOpenTicket={openTicket} />
                  ))}
                </AnimatePresence>
              </div>
            )}
          </div>
        </div>

        <AnimatePresence>
          {showBack && (
            <motion.button
              type="button"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 6 }}
              transition={{ duration: durations.micro / 1000 }}
              onClick={() => scrollRef.current?.scrollTo({ top: 1e9, behavior: reduced ? "auto" : "smooth" })}
              className="absolute bottom-[92px] right-5 z-10 flex h-8 w-8 items-center justify-center rounded-[6px] border border-[var(--seam)] bg-[var(--panel)] text-[var(--ink-2)] transition-colors hover:text-[var(--ink)] md:right-8"
              aria-label="回到底部"
            >
              <IconArrowDown size={14} />
            </motion.button>
          )}
        </AnimatePresence>

        <div className="shrink-0 border-t border-[var(--seam)] bg-[var(--panel)] px-4 pb-[88px] pt-3 md:px-6 md:pb-4">
          <div className="mx-auto w-full max-w-[760px]">
            <ChatInput onSend={send} onStop={stop} streaming={streaming} />
          </div>
        </div>
      </div>
    </GlobalShell>
  );
}
