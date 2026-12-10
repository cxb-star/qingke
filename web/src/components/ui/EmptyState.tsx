// 职责：空 / 错误 / 网络失败 / 401 鉴权 四态。受控：variant + title + description + action。
// reduced-motion 降级为纯淡入（无位移）。
import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { springs, durations, easing, isReducedMotion } from "../../motion/tokens";

export type EmptyVariant = "empty" | "error" | "network" | "auth";

export interface EmptyStateProps {
  variant?: EmptyVariant;
  title: string;
  description?: string;
  /** 操作按钮（如"重试"）；留空则不渲染 */
  action?: ReactNode;
  /** 图标（默认按 variant 给一个占位 emoji；留空则不显示图标） */
  icon?: ReactNode;
  className?: string;
}

const DEFAULT_ICON: Record<EmptyVariant, string> = {
  empty: "▢",
  error: "⚠",
  network: "⌁",
  auth: "🔒",
};

export function EmptyState({
  variant = "empty", title, description, action, icon, className = "",
}: EmptyStateProps) {
  const reduced = isReducedMotion();
  return (
    <motion.div
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={reduced ? { duration: durations.micro } : { type: "spring", ...springs.soft }}
      className={`flex flex-col items-center gap-3 py-12 text-center ${className}`}
      role="status"
      aria-live="polite"
    >
      <div
        className="flex h-14 w-14 items-center justify-center rounded-2xl text-2xl"
        style={{
          background: "var(--surface-2)",
          color: variant === "error" || variant === "network" ? "var(--c-danger)" : "var(--text-2)",
        }}
        aria-hidden
      >
        {icon ?? DEFAULT_ICON[variant]}
      </div>
      <div className="space-y-1">
        <h3 className="text-base font-semibold text-[var(--text)]">{title}</h3>
        {description && <p className="max-w-xs text-sm text-[var(--text-2)]">{description}</p>}
      </div>
      {action && (
        <motion.div
          initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: reduced ? 0 : durations.base / 1000, duration: durations.base, ease: easing }}
        >
          {action}
        </motion.div>
      )}
    </motion.div>
  );
}
