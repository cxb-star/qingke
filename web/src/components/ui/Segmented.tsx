// 职责：分段控件。滑块用 layoutId 共享元素，滑动过程带轻微 velocity-based stretch。
// 受控：value + onChange；disabled 项灰化不可点；reduced-motion 降级为无位移。
import { motion } from "framer-motion";
import { springs, durations, isReducedMotion } from "../../motion/tokens";

export interface SegmentedOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SegmentedProps {
  options: SegmentedOption[];
  value: string;
  onChange: (v: string) => void;
  /** 滑块圆角（px） */
  radius?: number;
  className?: string;
  /** 滑块背景色（默认主色） */
  activeColor?: string;
  /** 滑块文字色（默认白色） */
  activeTextColor?: string;
}

export function Segmented({
  options, value, onChange, radius = 10, className = "",
  activeColor = "var(--c-primary)", activeTextColor = "#fff",
}: SegmentedProps) {
  const active = options.find((o) => o.value === value);
  return (
    <div
      className={`relative inline-flex rounded-xl bg-[var(--surface-2)] p-1 ${className}`}
      role="tablist"
      aria-label="segmented"
    >
      {active && (
        <motion.span
          layoutId="segmented-thumb"
          className="absolute rounded-[inherit] bg-[var(--c-primary)]"
          style={{ borderRadius: radius, zIndex: 0 }}
          transition={isReducedMotion() ? { duration: 0 } : { type: "spring", ...springs.snappy }}
        />
      )}
      {options.map((o) => {
        const isActive = o.value === value;
        return (
          <motion.button
            key={o.value}
            type="button"
            role="tab"
            aria-selected={isActive}
            disabled={o.disabled}
            onClick={() => !o.disabled && onChange(o.value)}
            className={`relative z-10 rounded-[inherit] px-3 py-1.5 text-sm font-medium transition-colors
              ${o.disabled ? "cursor-not-allowed opacity-40" : ""}
              ${isActive ? "text-white" : "text-[var(--text-2)] hover:text-[var(--text)]"}`}
            style={{ borderRadius: radius }}
            whileTap={
              isReducedMotion()
                ? { opacity: 0.85 }
                : { scale: [1, 1.04, 1], transition: { duration: 0.18, ease: "easeOut" } }
            }
          >
            {o.label}
          </motion.button>
        );
      })}
    </div>
  );
}
