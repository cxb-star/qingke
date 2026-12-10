// 职责：受控 5 态按钮（idle/hover/pressed/loading/success/error）。
// pressed 用 spring.snappy；error 带 2 次衰减式横向抖动；loading 宽度不跳（文字淡出、指示器淡入）。
import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { springs, durations, isReducedMotion } from "../../motion/tokens";

export type ButtonState = "idle" | "loading" | "success" | "error";

export interface ButtonProps {
  children: ReactNode;
  state?: ButtonState;
  variant?: "primary" | "ghost";
  disabled?: boolean;
  onClick?: () => void;
  className?: string;
  onSettled?: () => void; // 抖动/形变动画结束回调，父组件据此把 state 复位
}

/** 2 次衰减式横向抖动：x 序列 0, 8, -6, 3, -1.5, 0；reduced-motion 时降级为纯淡出 */
const shakeX = { x: [0, 8, -6, 3, -1.5, 0] };

const vibrate = (ms: number) => { if (typeof navigator !== "undefined" && "vibrate" in navigator) navigator.vibrate(ms); };

export function Button({
  children, state = "idle", variant = "primary", disabled, onClick, className = "", onSettled,
}: ButtonProps) {
  const base =
    variant === "primary"
      ? "bg-[var(--c-primary)] text-white"
      : "bg-[var(--surface)] text-[var(--text)] border border-[var(--border)]";

  return (
    <motion.button
      type="button"
      disabled={disabled || state === "loading"}
      onClick={() => { vibrate(8); onClick?.(); }}
      animate={state === "error" ? { ...shakeX, transition: { duration: durations.macro, ease: "easeInOut" } } : { x: 0 }}
      onAnimationComplete={() => { if (state === "error") onSettled?.(); }}
      className={`relative overflow-hidden rounded-xl px-4 h-11 text-sm font-medium select-none
        ${base} ${className}`}
      style={{ boxShadow: "var(--shadow-1)" }}
      whileHover={isReducedMotion() ? { opacity: 0.92 } : { y: -1, transition: { type: "spring", ...springs.snappy } }}
      whileTap={{ scale: 0.96, transition: { type: "spring", ...springs.snappy } }}
    >
      {/* 主文字：loading 时淡出但占位保持（宽度不跳） */}
      <motion.span
        className="relative inline-flex items-center gap-2"
        animate={{ opacity: state === "loading" ? 0 : 1 }}
        transition={{ duration: durations.micro }}
      >
        {children}
        {state === "success" && (
          <motion.span
            initial={{ scale: 0.4, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ type: "spring", ...springs.snappy }}
            aria-label="成功"
          >✓</motion.span>
        )}
      </motion.span>

      {/* loading：旋转指示器淡入，不改变宽度 */}
      {state === "loading" && (
        <motion.span
          className="absolute inset-0 flex items-center justify-center"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: durations.micro }}
          aria-label="加载中"
        >
          <motion.span
            className="inline-block h-4 w-4 rounded-full border-2 border-white/40 border-t-white"
            animate={{ rotate: 360 }}
            transition={{ repeat: Infinity, duration: 0.7, ease: "linear" }}
          />
        </motion.span>
      )}

      {/* error：✕ 形变，抖动由外层 x 序列承担 */}
      {state === "error" && (
        <motion.span
          className="absolute right-3 top-1/2 -translate-y-1/2 text-[var(--c-danger)]"
          initial={{ scale: 0.4, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ type: "spring", ...springs.snappy }}
          aria-label="失败"
        >✕</motion.span>
      )}
    </motion.button>
  );
}
