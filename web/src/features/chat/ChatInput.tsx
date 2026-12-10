// 职责：对话页输入区。自适应高度 textarea + 发送/停止二合一按钮（形变动画而非瞬间替换）。
// 有内容时"灰色空心 → 主色实心"；流式中变"停止方块"（spring.snappy 形变）。
import { motion, AnimatePresence } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { springs, durations, easing, isReducedMotion } from "../../motion/tokens";

export interface ChatInputProps {
  onSend: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  disabled?: boolean;
}

export function ChatInput({ onSend, onStop, streaming, disabled }: ChatInputProps) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);

  // 自适应高度：按 scrollHeight 增长，上限 120px
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 120) + "px";
  }, [text]);

  const canSend = text.trim().length > 0 && !streaming;
  const reduced = isReducedMotion();

  const submit = () => {
    if (!canSend) return;
    onSend(text.trim());
    setText("");
  };

  return (
    <div className="flex items-end gap-2 rounded-2xl bg-[var(--surface)] p-2 shadow-[var(--shadow-1)]">
      <motion.div
        className="flex-1 px-2"
        animate={
          streaming
            ? { opacity: 0.5 }
            : { opacity: 1 }
        }
        transition={{ duration: durations.micro, ease: easing }}
      >
        <textarea
          ref={ref}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
          }}
          rows={1}
          disabled={disabled}
          placeholder={streaming ? "AI 正在回答…" : "输入问题，Enter 发送"}
          className="w-full resize-none bg-transparent py-2 text-[15px] text-[var(--text)] outline-none
            placeholder:text-[var(--text-2)] disabled:opacity-50"
          aria-label="消息输入"
        />
      </motion.div>

      {/* 发送 / 停止二合一按钮：共享 layoutId，形变而非替换 */}
      <div className="relative h-10 w-10 shrink-0">
        <AnimatePresence mode="wait">
          {streaming ? (
            <motion.button
              key="stop"
              type="button"
              onClick={onStop}
              initial={reduced ? { opacity: 0 } : { scale: 0.7, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={reduced ? { opacity: 0 } : { scale: 0.7, opacity: 0 }}
              transition={{ type: "spring", ...springs.snappy }}
              className="absolute inset-0 flex items-center justify-center rounded-xl bg-[var(--c-danger)]"
              aria-label="停止"
              whileHover={{ y: reduced ? 0 : -1 }}
              whileTap={{ scale: 0.92, transition: { type: "spring", ...springs.snappy } }}
            >
              {/* 停止方块（白底红框） */}
              <span className="block h-3.5 w-3.5 rounded-[3px] bg-white" />
            </motion.button>
          ) : (
            <motion.button
              key="send"
              type="button"
              onClick={submit}
              disabled={!canSend}
              initial={reduced ? { opacity: 0 } : { scale: 0.7, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={reduced ? { opacity: 0 } : { scale: 0.7, opacity: 0 }}
              transition={{ type: "spring", ...springs.snappy }}
              className={`absolute inset-0 flex items-center justify-center rounded-xl ${
                canSend
                  ? "bg-[var(--c-primary)] text-white shadow-[var(--shadow-1)]"
                  : "bg-[var(--surface-2)] text-[var(--text-2)]"
              } disabled:cursor-not-allowed`}
              aria-label="发送"
              whileHover={canSend && !reduced ? { y: -1, transition: { type: "spring", ...springs.snappy } } : undefined}
              whileTap={canSend ? { scale: 0.92, transition: { type: "spring", ...springs.snappy } } : undefined}
            >
              {/* 箭头：主色实心态白色，空心态灰 */}
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" className={canSend ? "text-white" : "text-[var(--text-2)]"}>
                <path d="M8 3v10M8 3L4 7M8 3l4 4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </motion.button>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
