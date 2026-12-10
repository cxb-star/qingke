// 职责：断网 / 5xx 全局横幅。navigator.onLine 监听 + SSE 断流信号，顶部滑入；点击重试。
// reduced-motion 降级为纯淡入。
import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { springs, isReducedMotion } from "../../motion/tokens";

export interface NetworkBannerProps {
  /** 外部注入的断流/5xx 信号（SSE onAborted("network") 或 client 500） */
  externalError?: string | null;
  onRetry?: () => void;
  onDismiss?: () => void;
}

export function NetworkBanner({ externalError, onRetry, onDismiss }: NetworkBannerProps) {
  const [offline, setOffline] = useState(!navigator.onLine);
  const reduced = isReducedMotion();

  useEffect(() => {
    const on = () => setOffline(false);
    const off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);

  const show = offline || !!externalError;
  if (!show) return null;

  return (
    <motion.div
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: -40 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -40, transition: { duration: 0.12 } }}
      transition={{ type: "spring", ...springs.snappy }}
      className="absolute inset-x-0 top-0 z-40 flex items-center gap-3 border-b border-[var(--border)]
        bg-[var(--surface)] px-4 py-2.5 shadow-[var(--shadow-1)]"
      role="alert"
    >
      <span className="text-sm text-[var(--c-danger)]">
        {offline ? "网络已断开" : externalError === "5xx" ? "服务暂时不可用" : externalError}
      </span>
      <span className="flex-1" />
      {onRetry && (
        <motion.button
          type="button"
          onClick={onRetry}
          className="rounded-lg bg-[var(--c-primary)] px-3 py-1 text-xs font-medium text-white"
          whileTap={{ scale: 0.95, transition: { type: "spring", ...springs.snappy } }}
        >
          重试
        </motion.button>
      )}
      {onDismiss && (
        <motion.button
          type="button"
          onClick={onDismiss}
          className="rounded-lg px-2 py-1 text-xs text-[var(--text-2)] hover:bg-[var(--surface-2)]"
          aria-label="关闭"
        >
          ✕
        </motion.button>
      )}
    </motion.div>
  );
}
