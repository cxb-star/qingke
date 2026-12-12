// 分段控件：方角、1px 描边、选中项用 raised 底而不是彩色块。
import { motion } from "framer-motion";
import { isReducedMotion } from "../../motion/tokens";

export interface SegmentedOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SegmentedProps {
  options: SegmentedOption[];
  value: string;
  onChange: (v: string) => void;
  radius?: number;
  className?: string;
  activeColor?: string;
  activeTextColor?: string;
}

export function Segmented({ options, value, onChange, radius = 5, className = "" }: SegmentedProps) {
  const active = options.find((o) => o.value === value);
  return (
    <div
      className={`relative inline-flex rounded-[6px] border border-[var(--seam)] bg-[var(--raised)] p-0.5 ${className}`}
      role="tablist"
    >
      {active && (
        <motion.span
          layoutId="segmented-thumb"
          className="absolute inset-y-0.5 rounded-[4px] bg-[var(--panel)] shadow-[inset_0_0_0_1px_var(--seam-strong)]"
          style={{ width: `${100 / options.length}%`, left: `${(options.findIndex((o) => o.value === value) / options.length) * 100}%` }}
          transition={isReducedMotion() ? { duration: 0 } : { type: "spring", stiffness: 420, damping: 34 }}
        />
      )}
      {options.map((o) => {
        const isActive = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="tab"
            aria-selected={isActive}
            disabled={o.disabled}
            onClick={() => !o.disabled && onChange(o.value)}
            className={`relative z-10 h-6 rounded-[4px] px-2.5 text-[11.5px] font-medium transition-colors
              ${o.disabled ? "cursor-not-allowed opacity-40" : ""}
              ${isActive ? "text-[var(--ink)]" : "text-[var(--ink-3)] hover:text-[var(--ink-2)]"}`}
            style={{ borderRadius: radius }}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
