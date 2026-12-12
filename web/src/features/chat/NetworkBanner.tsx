// 职责：断网 / 5xx 全局横幅。navigator.onLine 监听 + SSE 断流信号，顶部滑入；点击重试。
// reduced-motion 降级为纯淡入。
import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { springs, isReducedMotion } from "../../motion/tokens";
import { IconClose } from "../../components/icons";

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
      className="absolute inset-x-0 top-0 z-40 flex items-center gap-3 border-b border-[var(--seam)]
        bg-[var(--raised)] px-4 py-2"
      role="alert"
    >
      <span className="h-1.5 w-1.5 rounded-[2px]" style={{ background: "var(--stop)" }} aria-hidden />
      <span className="text-[12px] text-[var(--ink)]">
        {offline ? "网络已断开" : externalError === "5xx" ? "服务暂时不可用" : externalError}
      </span>
      <span className="flex-1" />
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="h-6 rounded-[4px] border border-[var(--seam-strong)] px-2 text-[11px] text-[var(--ink-2)] hover:text-[var(--ink)]"
        >
          重试
        </button>
      )}
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="px-1 text-[var(--ink-3)] hover:text-[var(--ink)]"
          aria-label="关闭"
        >
          <IconClose size={12} />
        </button>
      )}
    </motion.div>
  );
}
