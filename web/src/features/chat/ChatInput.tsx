// 输入区：一行可自适应的输入，右侧一个方角发送键（流式时变为停止）。
// 键位提示作为等宽小字，与输入同一基线，不做说明性段落。
import { motion, AnimatePresence } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { isReducedMotion, durations, easing } from "../../motion/tokens";
import { IconSend, IconStop } from "../../components/icons";

export interface ChatInputProps {
  onSend: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  disabled?: boolean;
}

export function ChatInput({ onSend, onStop, streaming, disabled }: ChatInputProps) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  const reduced = isReducedMotion();

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 168)}px`;
  }, [text]);

  const canSend = text.trim().length > 0 && !streaming && !disabled;
  const submit = () => {
    if (!canSend) return;
    onSend(text.trim());
    setText("");
  };

  return (
    <div
      className="flex items-end gap-2 rounded-[8px] border border-[var(--seam)] bg-[var(--raised)] px-2.5 py-2
        transition-colors focus-within:border-[var(--seam-strong)]"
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
        placeholder={streaming ? "回答生成中…" : "输入问题，Enter 发送"}
        className="max-h-[168px] w-full resize-none bg-transparent py-1 text-[14px] leading-[1.6] text-[var(--ink)]
          outline-none placeholder:text-[var(--ink-3)] disabled:opacity-60"
        aria-label="消息输入"
      />
      <div className="flex shrink-0 items-center gap-1.5 pb-0.5">
        <span className="mono hidden text-[10px] text-[var(--ink-3)] sm:block">⏎</span>
        <div className="relative h-8 w-8">
          <AnimatePresence mode="wait" initial={false}>
            {streaming ? (
              <motion.button
                key="stop"
                type="button"
                onClick={onStop}
                initial={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.9 }}
                transition={{ duration: durations.micro / 1000, ease: easing }}
                className="absolute inset-0 flex items-center justify-center rounded-[6px] border border-[var(--stop)]/50 bg-[var(--stop)]/12 text-[var(--stop)] transition-colors hover:bg-[var(--stop)]/20"
                aria-label="停止生成"
              >
                <IconStop size={14} />
              </motion.button>
            ) : (
              <motion.button
                key="send"
                type="button"
                onClick={submit}
                disabled={!canSend}
                initial={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.9 }}
                transition={{ duration: durations.micro / 1000, ease: easing }}
                className={`absolute inset-0 flex items-center justify-center rounded-[6px] transition-colors
                  ${canSend
                    ? "bg-[var(--accent)] text-[var(--accent-ink)] hover:brightness-110"
                    : "border border-[var(--seam)] bg-transparent text-[var(--ink-3)]"}`}
                aria-label="发送"
              >
                <IconSend size={14} />
              </motion.button>
            )}
          </AnimatePresence>
        </div>
      </div>
    </div>
  );
}
