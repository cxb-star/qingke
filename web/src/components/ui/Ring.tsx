// 职责：环形进度（stroke-dashoffset 从 0 绘制到目标值 + 中心 count-up 数字）。受控。
// 低置信度（pct < 0.6）自动切语义色 + 可选"转人工"建议按钮（脉冲 2 次后静止）。
import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { CountUp } from "./CountUp";
import { springs, durations, easing, isReducedMotion } from "../../motion/tokens";

export interface RingProps {
  pct: number; // 0–1
  size?: number;
  strokeWidth?: number;
  /** 低于阈值自动切警告色 */
  warnThreshold?: number;
  /** 中心文字（留空则显示 count-up 百分比） */
  label?: string;
  color?: string;
  warnColor?: string;
  showHintButton?: boolean;
  onHintClick?: () => void;
  hintLabel?: string;
}

export function Ring({
  pct, size = 80, strokeWidth = 6, warnThreshold = 0.6,
  label, color, warnColor, showHintButton = false, onHintClick, hintLabel = "转人工",
}: RingProps) {
  const R = (size - strokeWidth) / 2;
  const C = 2 * Math.PI * R;
  const isLow = pct < warnThreshold;
  const stroke = color ?? (isLow ? "var(--c-warn)" : "var(--c-primary)");
  const [hintVisible, setHintVisible] = useState(false);

  // 低置信度时延迟 400ms 出现"转人工"建议，脉冲 2 次后静止
  useEffect(() => {
    if (!showHintButton || !isLow || hintVisible) return;
    const t = setTimeout(() => setHintVisible(true), 400);
    return () => clearTimeout(t);
  }, [showHintButton, isLow, hintVisible]);

  return (
    <div className="inline-flex flex-col items-center gap-2">
      <div className="relative" style={{ width: size, height: size }}>
        <svg width={size} height={size} className="-rotate-90">
          <circle cx={size / 2} cy={size / 2} r={R} fill="none" stroke="var(--surface-2)" strokeWidth={strokeWidth} />
          <motion.circle
            cx={size / 2} cy={size / 2} r={R} fill="none"
            stroke={stroke} strokeWidth={strokeWidth} strokeLinecap="round"
            strokeDasharray={C}
            initial={{ strokeDashoffset: C }}
            animate={{ strokeDashoffset: C * (1 - Math.max(0, Math.min(1, pct))) }}
            transition={isReducedMotion() ? { duration: 0 } : { duration: durations.macro, ease: "easeOut" }}
            style={{ transition: "stroke var(--t-base) var(--ease)" }}
          />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center">
          {label ?? (
            <CountUp value={Math.round(pct * 100)} suffix="%" fromZero className="font-semibold" />
          )}
        </div>
      </div>
      {showHintButton && hintVisible && (
        <motion.button
          type="button"
          onClick={onHintClick}
          initial={{ opacity: 0, scale: isReducedMotion() ? 1 : 0.85 }}
          animate={
            isReducedMotion()
              ? { opacity: 1 }
              : { opacity: 1, scale: [1, 1.06, 1, 1.06, 1] }
          }
          transition={
            isReducedMotion()
              ? { duration: durations.micro }
              : { duration: 0.6, ease: easing, times: [0, 0.25, 0.5, 0.75, 1] }
          }
          className="rounded-full bg-[var(--c-warn)] px-3 py-1 text-xs font-medium text-white"
          style={{ color: "#fff" }}
        >
          {hintLabel}
        </motion.button>
      )}
    </div>
  );
}
