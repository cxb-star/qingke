// 工单状态轨：四个等宽区段，已完成段填充语义色、当前段描边、未到段留空。
// 这不是圆点步进条——它是一条「进度尺」，和工单详情里的时间线用同一套刻度语言。
import { motion } from "framer-motion";
import { TICKET_STATUSES, TICKET_STATUS_LABELS, TICKET_STATUS_COLOR } from "../../api/adapters";
import type { TicketStatus } from "../../api/types";
import { isReducedMotion, durations, easing } from "../../motion/tokens";

export interface TicketStepperProps {
  current: TicketStatus;
  onPick: (next: TicketStatus) => void;
  pending?: boolean;
}

export function TicketStepper({ current, onPick, pending }: TicketStepperProps) {
  const idx = TICKET_STATUSES.indexOf(current);
  const reduced = isReducedMotion();

  return (
    <div className="w-full" role="group" aria-label="工单状态">
      <div className="flex gap-1.5">
        {TICKET_STATUSES.map((s, i) => {
          const done = i < idx;
          const active = i === idx;
          const clickable = i === idx + 1 && !pending;
          const color = TICKET_STATUS_COLOR[s];
          return (
            <button
              key={s}
              type="button"
              disabled={!clickable}
              onClick={() => clickable && onPick(s)}
              aria-label={clickable ? `流转到${TICKET_STATUS_LABELS[s]}` : TICKET_STATUS_LABELS[s]}
              aria-current={active ? "step" : undefined}
              className={`group relative flex-1 pt-2 text-left ${clickable ? "cursor-pointer" : "cursor-default"}`}
            >
              {/* 刻度线 */}
              <span className="relative block h-[3px] w-full overflow-hidden rounded-full bg-[var(--seam)]">
                <motion.span
                  className="absolute inset-y-0 left-0 rounded-full"
                  style={{ background: color }}
                  initial={false}
                  animate={{ width: done || active ? "100%" : "0%" }}
                  transition={reduced ? { duration: 0 } : { duration: durations.macro / 1000, ease: easing }}
                />
              </span>
              <span className="mt-1.5 flex items-center gap-1">
                <span
                  className="block h-1 w-1 rounded-[1px]"
                  style={{ background: done || active ? color : "var(--ink-3)", opacity: done || active ? 1 : 0.5 }}
                  aria-hidden
                />
                <span
                  className={`text-[11px] transition-colors ${active ? "font-semibold text-[var(--ink)]" : "text-[var(--ink-3)] group-hover:text-[var(--ink-2)]"}`}
                >
                  {TICKET_STATUS_LABELS[s]}
                </span>
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
