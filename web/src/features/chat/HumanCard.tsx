// 职责：need_human 转人工卡片。ticket_no 以翻牌（flip）逐位显示；
// "查看工单" 触发共享元素转场（layoutId 飞入工单页）+ 跳 #tickets。
import { motion } from "framer-motion";
import { springs, durations, staggerDelay, isReducedMotion } from "../../motion/tokens";

export interface HumanCardProps {
  ticketNo: string;
  onOpenTicket?: (no: string) => void;
}

const EASE: [number, number, number, number] = [0.2, 0.8, 0.2, 1];

export function HumanCard({ ticketNo, onOpenTicket }: HumanCardProps) {
  const chars = ticketNo ? ticketNo.split("") : [];
  const reduced = isReducedMotion();

  return (
    <motion.div
      layoutId={`human-card-${ticketNo}`}
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", ...springs.snappy }}
      className="mt-2 w-full rounded-xl bg-[var(--c-warn)]/10 p-3 ring-1 ring-[var(--c-warn)]/40"
    >
      <div className="mb-1 text-xs font-medium" style={{ color: "var(--c-warn)" }}>
        已转人工
      </div>
      <div className="flex items-center gap-2">
        <div className="flex overflow-hidden rounded-md bg-[var(--surface)] px-2 py-1 font-mono text-sm">
          {chars.map((ch, i) => (
            <motion.span
              key={i}
              initial={reduced ? { opacity: 0 } : { opacity: 0, rotateX: -90 }}
              animate={{ opacity: 1, rotateX: 0 }}
              transition={{ delay: reduced ? 0 : staggerDelay(i + 1), duration: durations.base, ease: EASE }}
              className="inline-block"
              style={{ transformOrigin: "center bottom", transformStyle: "preserve-3d" }}
            >
              {ch}
            </motion.span>
          ))}
        </div>
        <motion.button
          type="button"
          onClick={() => onOpenTicket?.(ticketNo)}
          initial={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.9 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ delay: reduced ? 0 : staggerDelay(chars.length + 1), type: "spring", ...springs.snappy }}
          className="shrink-0 rounded-lg bg-[var(--c-primary)] px-3 py-1.5 text-xs font-medium text-white hover:bg-[var(--c-primary-strong)]"
          whileTap={{ scale: 0.95, transition: { type: "spring", ...springs.snappy } }}
          aria-label={`查看工单 ${ticketNo}`}
        >
          查看工单
        </motion.button>
      </div>
    </motion.div>
  );
}
