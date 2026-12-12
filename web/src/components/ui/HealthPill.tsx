// 健康指示：一个小方块 + 文字。不发散光晕——用 2px 方块的颜色和一条 6px 的进度式呼吸表达状态。
import { motion } from "framer-motion";
import { isReducedMotion } from "../../motion/tokens";

export type HealthState = "ok" | "slow" | "down";

export interface HealthPillProps {
  state: HealthState;
  onClick?: () => void;
  /** 紧凑模式只显示方块 */
  compact?: boolean;
}

const COLOR: Record<HealthState, string> = {
  ok: "var(--live)",
  slow: "var(--hold)",
  down: "var(--stop)",
};
const LABEL: Record<HealthState, string> = {
  ok: "在线",
  slow: "缓慢",
  down: "离线",
};

export function HealthPill({ state, onClick, compact }: HealthPillProps) {
  const reduced = isReducedMotion();
  return (
    <motion.button
      type="button"
      onClick={onClick}
      className={`flex h-7 items-center gap-1.5 rounded-[6px] border border-[var(--seam)] px-2 transition-colors
        hover:border-[var(--seam-strong)] hover:bg-[var(--raised)] ${compact ? "justify-center" : ""}`}
      aria-label={`后端健康：${LABEL[state]}`}
      whileTap={reduced ? undefined : { scale: 0.97 }}
    >
      <motion.span
        className="block h-1.5 w-1.5 rounded-[2px]"
        style={{ background: COLOR[state] }}
        animate={
          reduced ? { opacity: 1 }
            : state === "ok" ? { opacity: [1, 0.35, 1] }
            : state === "slow" ? { opacity: [1, 0.2, 1] }
            : { opacity: 1 }
        }
        transition={
          reduced ? { duration: 0 }
            : state === "ok" ? { duration: 2.6, repeat: Infinity, ease: "easeInOut" }
            : state === "slow" ? { duration: 1.1, repeat: Infinity, ease: "easeInOut" }
            : { duration: 0 }
        }
      />
      {!compact && <span className="text-[11px] font-medium" style={{ color: COLOR[state] }}>{LABEL[state]}</span>}
    </motion.button>
  );
}
