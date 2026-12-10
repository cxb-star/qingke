// 职责：消息气泡。用户右对齐主色底 / AI 左对齐 surface 底。
// 收尾编排（done 帧后）：来源 chip → 置信度环 + count-up → 低置信"转人工"建议 → need_human 卡片，按 stagger 依次入场。
// 入场动画用 useMountSequence 统一驱动（挂载后下一帧置 active=true），避免 motion 组件被反复重渲染卡死在 initial。
import { motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { Ring } from "../../components/ui/Ring";
import { springs, isReducedMotion } from "../../motion/tokens";
import type { ChatMessage } from "./chatStore";
import { HumanCard } from "./HumanCard";
import { Button } from "../../components/ui/Button";

/** 挂载后下一帧置 active，确保 motion 的 initial→animate 必然重放（避免 StrictMode/重渲染吞掉入场） */
function useArm() {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => setArmed(true));
    return () => cancelAnimationFrame(id);
  }, []);
  return armed;
}

export interface MessageBubbleProps {
  msg: ChatMessage;
  onRetry: (id: string) => void;
  /** 点击"查看工单"跳工单页（共享元素转场） */
  onOpenTicket?: (no: string) => void;
}

function ThinkingDots() {
  return (
    <span className="inline-flex items-center gap-1 px-1 py-1" aria-label="思考中">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="inline-block h-1.5 w-1.5 rounded-full bg-[var(--text-2)]"
          animate={{ opacity: [0.3, 1, 0.3] }}
          transition={{ duration: 1.2, repeat: Infinity, delay: i * 0.2 }}
        />
      ))}
    </span>
  );
}

function BreathingCursor() {
  return (
    <motion.span
      className="inline-block h-4 w-0.5 bg-[var(--c-primary)] align-middle"
      animate={{ opacity: [0.4, 1] }}
      transition={{ duration: 0.9, repeat: Infinity, repeatType: "mirror" }}
      aria-hidden
    />
  );
}

function ClosingBlock({ meta, onHint, onOpenTicket }: { meta: NonNullable<ChatMessage["meta"]>; onHint: () => void; onOpenTicket?: (no: string) => void }) {
  const reduced = isReducedMotion();
  const armed = useArm();
  const srcCount = meta.sources?.length ?? 0;

  const initial = reduced
    ? { opacity: 0 }
    : { opacity: 0, scale: 0.85, y: 4 };
  const active = { opacity: 1, scale: 1, y: 0 };

  return (
    <div>
      {srcCount > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {meta.sources!.map((src, i) => (
            <a
              key={src}
              href="#"
              onClick={(e) => e.preventDefault()}
              className="rounded-full bg-[var(--surface-2)] px-2.5 py-1 text-xs text-[var(--text-2)] hover:text-[var(--c-primary)]"
              style={{
                opacity: armed ? 1 : 0,
                transform: armed ? "none" : "scale(0.85) translateY(4px)",
                transition: reduced
                  ? "opacity 120ms ease"
                  : `opacity 220ms cubic-bezier(0.2,0.8,0.2,1) ${i * 50}ms, transform 220ms cubic-bezier(0.2,0.8,0.2,1) ${i * 50}ms`,
              }}
            >
              {src}
            </a>
          ))}
        </div>
      )}

      {(meta.confidence !== undefined || meta.need_human) && (
        <div className="mt-3 flex items-start gap-3">
          {meta.confidence !== undefined && (
            <div
              style={{
                opacity: armed ? 1 : 0,
                transform: armed ? "none" : "translateY(6px)",
                transition: reduced
                  ? "opacity 120ms ease"
                  : `opacity 220ms cubic-bezier(0.2,0.8,0.2,1) ${srcCount * 50}ms, transform 220ms cubic-bezier(0.2,0.8,0.2,1) ${srcCount * 50}ms`,
              }}
            >
              <Ring
                pct={meta.confidence}
                size={52}
                strokeWidth={5}
                showHintButton={meta.confidence < 0.6}
                hintLabel="转人工"
                onHintClick={onHint}
              />
            </div>
          )}
          {meta.need_human && (
            <div
              style={{
                opacity: armed ? 1 : 0,
                transform: armed ? "none" : "translateY(6px)",
                transition: reduced
                  ? "opacity 120ms ease"
                  : "opacity 220ms cubic-bezier(0.2,0.8,0.2,1) 150ms, transform 220ms cubic-bezier(0.2,0.8,0.2,1) 150ms",
              }}
            >
              <HumanCard ticketNo={meta.ticket_no ?? ""} onOpenTicket={onOpenTicket} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function MessageBubble({ msg, onRetry, onOpenTicket }: MessageBubbleProps) {
  const isUser = msg.role === "user";
  const meta = msg.meta;
  const streaming = meta?.streaming ?? false;
  const interrupted = meta?.interrupted ?? false;
  const failed = meta?.failed ?? false;
  const hasText = msg.text.length > 0;
  const reduced = isReducedMotion();

  return (
    <motion.div
      layout
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ type: "spring", ...springs.snappy }}
      className={`flex ${isUser ? "justify-end" : "justify-start"} px-1`}
    >
      <div
        className={`max-w-[78%] rounded-2xl px-4 py-3 text-[15px] leading-relaxed
          ${isUser ? "rounded-br-md bg-[var(--c-primary)] text-white" : "rounded-bl-md bg-[var(--surface)] text-[var(--text)] shadow-[var(--shadow-1)]"}`}
      >
        {isUser ? (
          <p className="whitespace-pre-wrap">{msg.text}</p>
        ) : (
          <>
            <div className="relative">
              {!hasText && streaming && <ThinkingDots />}
              {(!hasText && (meta?.need_human || meta?.confidence !== undefined)) && (
                <p className="whitespace-pre-wrap text-[var(--text-2)] text-sm">AI 未能直接给出答案，请查看下方转人工卡片</p>
              )}
              {hasText && (
                <p className="whitespace-pre-wrap">
                  {msg.text}
                  {streaming && <BreathingCursor />}
                </p>
              )}
            </div>

            {!streaming && meta && (hasText || meta.need_human || meta.confidence !== undefined) && (
              <ClosingBlock meta={meta} onHint={() => {}} onOpenTicket={onOpenTicket} />
            )}

            {(interrupted || failed) && (
              <div className="mt-3 flex items-center gap-2 border-t border-[var(--border)] pt-3">
                <span className="text-xs text-[var(--text-2)]">{interrupted ? "已中断" : "回答失败"}</span>
                <Button variant="ghost" onClick={() => onRetry(msg.id)}>重试</Button>
              </div>
            )}
          </>
        )}
      </div>
    </motion.div>
  );
}
