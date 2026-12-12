// 转人工：不是失败卡片，而是一张「交接单」——工单号以等宽逐字落位，右侧一个明确的跳转箭头。
import { motion } from "framer-motion";
import { isReducedMotion, staggerDelay } from "../../motion/tokens";
import { IconChevronRight } from "../../components/icons";

export interface HumanCardProps {
  ticketNo: string;
  onOpenTicket?: (no: string) => void;
}

export function HumanCard({ ticketNo, onOpenTicket }: HumanCardProps) {
  const chars = ticketNo ? ticketNo.split("") : [];
  const reduced = isReducedMotion();

  return (
    <motion.div
      layoutId={`human-card-${ticketNo}`}
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className="flex flex-wrap items-center gap-x-2.5 gap-y-1"
    >
      <span className="text-[11px] font-medium" style={{ color: "var(--hold)" }}>已交接人工</span>
      {chars.length > 0 && (
        <span className="mono inline-flex text-[12px] tracking-[0.02em] text-[var(--ink)]" aria-label={`工单号 ${ticketNo}`}>
          {chars.map((ch, i) => (
            <motion.span
              key={i}
              initial={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: reduced ? 0 : staggerDelay(i) / 1000, duration: 0.12 }}
              className="inline-block"
            >
              {ch}
            </motion.span>
          ))}
        </span>
      )}
      <button
        type="button"
        onClick={() => onOpenTicket?.(ticketNo)}
        className="inline-flex h-6 items-center gap-0.5 rounded-[4px] border border-[var(--seam)] px-1.5 text-[11px] text-[var(--ink-2)] transition-colors hover:border-[var(--seam-strong)] hover:text-[var(--ink)]"
        aria-label={`查看工单 ${ticketNo}`}
      >
        查看工单 <IconChevronRight size={11} />
      </button>
    </motion.div>
  );
}
