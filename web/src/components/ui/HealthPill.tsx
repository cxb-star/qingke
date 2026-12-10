// 职责：顶栏健康状态胶囊。绿=呼吸光晕 / 黄=慢闪 / 红=静态；状态变化时颜色渐变过渡；
// 点击展开诊断 Sheet（由父级控制）。
import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { durations, easing, isReducedMotion } from "../../motion/tokens";

export type HealthState = "ok" | "slow" | "down";

export interface HealthPillProps {
  state: HealthState;
  onClick?: () => void;
}

const COLOR: Record<HealthState, string> = {
  ok: "var(--c-success)",
  slow: "var(--c-warn)",
  down: "var(--c-danger)",
};
const LABEL: Record<HealthState, string> = {
  ok: "正常",
  slow: "缓慢",
  down: "离线",
};

export function HealthPill({ state, onClick }: HealthPillProps) {
  const reduced = isReducedMotion();
  const [pulse, setPulse] = useState(true);

  // 呼吸光晕（ok）/ 慢闪（slow）/ 静态（down）
  useEffect(() => {
    setPulse(state !== "down");
  }, [state]);

  return (
    <motion.button
      type="button"
      onClick={onClick}
      className="relative flex items-center gap-2 rounded-full bg-[var(--surface-2)] px-3 py-1.5
        ring-1 ring-[var(--border)]"
      aria-label={`健康状态：${LABEL[state]}`}
      whileTap={{ scale: 0.94, transition: { type: "spring", stiffness: 420, damping: 32 } }}
      whileHover={{ y: reduced ? 0 : -1 }}
    >
      <motion.span
        className="relative inline-block h-2.5 w-2.5 rounded-full"
        style={{ background: COLOR[state] }}
        animate={
          reduced
            ? { opacity: 1 }
            : state === "ok"
              ? { opacity: [1, 0.5, 1], scale: [1, 1.4, 1] }
              : state === "slow"
                ? { opacity: [1, 0.3, 1] }
                : { opacity: 1 }
        }
        transition={
          reduced
            ? { duration: 0 }
            : state === "ok"
              ? { duration: 2.4, repeat: Infinity, ease: "easeInOut" }
              : state === "slow"
                ? { duration: 1.4, repeat: Infinity, ease: "easeInOut" }
                : { duration: 0 }
        }
      >
        {/* 呼吸光晕 */}
        {!reduced && state === "ok" && (
          <motion.span
            className="absolute inset-0 rounded-full"
            style={{ background: COLOR.ok, filter: "blur(4px)" }}
            animate={{ opacity: [0.4, 0, 0.4], scale: [1, 1.8, 1] }}
            transition={{ duration: 2.4, repeat: Infinity, ease: "easeInOut" }}
          />
        )}
      </motion.span>
      <span className="text-xs font-medium" style={{ color: COLOR[state] }}>
        {LABEL[state]}
      </span>
    </motion.button>
  );
}
