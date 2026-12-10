// 职责：骨架屏 shimmer（长条 / 圆形 / 列表行 三型）。受控：visible + variant + 行数。
// reduced-motion 时关闭 shimmer，仅保留静态灰底。
import { motion } from "framer-motion";
import { durations, isReducedMotion } from "../../motion/tokens";

export interface SkeletonProps {
  visible?: boolean;
  variant?: "line" | "circle" | "list";
  lines?: number;
  className?: string;
}

function Shimmer() {
  const reduced = isReducedMotion();
  return (
    <motion.div
      className="absolute inset-0"
      initial={reduced ? { opacity: 1 } : { x: "-100%" }}
      animate={
        reduced
          ? { opacity: 1 }
          : { x: "100%" }
      }
      transition={
        reduced ? {} : { duration: 1.4, repeat: Infinity, ease: "linear" }
      }
      style={{
        background: "linear-gradient(90deg, transparent, rgba(255,255,255,0.18), transparent)",
      }}
    />
  );
}

export function Skeleton({ visible = true, variant = "line", lines = 3, className = "" }: SkeletonProps) {
  if (!visible) return null;
  const base = "relative overflow-hidden rounded-lg bg-[var(--surface-2)]";

  if (variant === "circle") {
    return (
      <div className={`relative h-10 w-10 rounded-full bg-[var(--surface-2)] overflow-hidden ${className}`}>
        <Shimmer />
      </div>
    );
  }
  if (variant === "list") {
    return (
      <div className={`space-y-2 ${className}`}>
        {Array.from({ length: lines }).map((_, i) => (
          <div key={i} className={`flex items-center gap-3 ${base} h-12 px-3`}>
            <div className="h-8 w-8 shrink-0 rounded-full bg-[var(--border)]" />
            <div className="flex-1 space-y-1.5">
              <div className="h-3 w-2/3 rounded bg-[var(--border)]" />
              <div className="h-2.5 w-1/3 rounded bg-[var(--border)]" />
            </div>
            <div className="h-5 w-5 rounded bg-[var(--border)]" />
            <Shimmer />
          </div>
        ))}
      </div>
    );
  }
  // line
  return (
    <div className={className}>
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className={`${base} mb-2 h-3.5`} style={{ width: i % 2 === 0 ? "100%" : "60%" }}>
          <Shimmer />
        </div>
      ))}
    </div>
  );
}
