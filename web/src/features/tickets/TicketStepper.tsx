// 职责：工单状态步进条。指示点以弹簧滑到目标状态、连线填充色按进度推进；
// 完成态（closed）撒一次克制的对勾描边动画（≤600ms，不重复）；失败抖动由行组件负责。
import { motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { TICKET_STATUSES } from "../../api/adapters";
import type { TicketStatus } from "../../api/types";
import { springs, durations, easing, isReducedMotion } from "../../motion/tokens";

export interface TicketStepperProps {
  current: TicketStatus;
  onPick: (next: TicketStatus) => void;
  /** 正在流转（行内微型 loading） */
  pending?: boolean;
}

const LABELS: Record<TicketStatus, string> = {
  open: "待处理",
  assigned: "已派单",
  in_progress: "处理中",
  resolved: "已解决",
  closed: "已关闭",
};

export function TicketStepper({ current, onPick, pending }: TicketStepperProps) {
  const idx = TICKET_STATUSES.indexOf(current);
  const completed = current === "closed";
  const [checkDrawn, setCheckDrawn] = useState(false);
  const reduced = isReducedMotion();

  // 完成态：对勾描边播放一次（stroke-dashoffset 100%→0，≤600ms）
  useEffect(() => {
    if (completed) {
      const t = setTimeout(() => setCheckDrawn(true), 100);
      return () => clearTimeout(t);
    }
    setCheckDrawn(false);
  }, [completed]);

  return (
    <div className="w-full">
      {/* 步进点 + 连线 */}
      <div className="relative flex items-center justify-between px-1">
        {/* 连线底 */}
        <div className="absolute left-3 right-3 top-1/2 h-0.5 -translate-y-1/2 rounded bg-[var(--surface-2)]" />
        {/* 连线填充（按进度推进） */}
        <motion.div
          className="absolute left-3 top-1/2 h-0.5 -translate-y-1/2 rounded bg-[var(--c-primary)]"
          style={{ right: "auto", width: `calc(${(idx / (TICKET_STATUSES.length - 1)) * 100}% - 24px)` }}
          initial={reduced ? { width: `calc(${(idx / (TICKET_STATUSES.length - 1)) * 100}% - 24px)` } : { width: 0 }}
          animate={{ width: `calc(${(idx / (TICKET_STATUSES.length - 1)) * 100}% - 24px)` }}
          transition={reduced ? {} : { type: "spring", ...springs.snappy }}
        />
        {TICKET_STATUSES.map((s, i) => {
          const done = i < idx;
          const active = i === idx;
          const clickable = i === idx + 1; // 只能点"下一状态"
          return (
            <div key={s} className="relative z-10 flex flex-col items-center">
              <motion.button
                type="button"
                disabled={!clickable || pending}
                onClick={() => clickable && onPick(s)}
                aria-label={LABELS[s]}
                initial={false}
                animate={{
                  scale: active ? 1.15 : 1,
                  backgroundColor: done || active ? "var(--c-primary)" : "var(--surface-2)",
                }}
                transition={reduced ? {} : { type: "spring", ...springs.snappy }}
                className={`flex h-6 w-6 items-center justify-center rounded-full text-[10px] font-medium
                  ${clickable ? "cursor-pointer ring-2 ring-[var(--c-primary)]/40" : ""}
                  ${active ? "text-white" : done ? "text-white" : "text-[var(--text-2)]"}`}
                style={{ background: done || active ? "var(--c-primary)" : "var(--surface-2)" }}
              >
                {done ? (
                  <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                    <path d="M2.5 6.5L5 9l4.5-5" stroke="white" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                ) : (
                  <span>{i + 1}</span>
                )}
              </motion.button>
              <span className={`mt-1.5 text-[10px] ${active ? "font-semibold text-[var(--text)]" : "text-[var(--text-2)]"}`}>
                {LABELS[s]}
              </span>
            </div>
          );
        })}
      </div>

      {/* 完成态：克制的对勾描边（播放一次） */}
      {completed && (
        <div className="relative mx-auto mt-4 h-10 w-10">
          <svg className="h-full w-full -rotate-90" viewBox="0 0 40 40">
            <circle cx="20" cy="20" r="18" fill="none" stroke="var(--c-success)" strokeWidth="2.5" opacity="0.2" />
            {checkDrawn && (
              <motion.circle
                cx="20" cy="20" r="18" fill="none"
                stroke="var(--c-success)" strokeWidth="2.5" strokeLinecap="round"
                strokeDasharray={2 * Math.PI * 18}
                initial={{ strokeDashoffset: 2 * Math.PI * 18 }}
                animate={{ strokeDashoffset: 0 }}
                transition={{ duration: 0.5, ease: easing }}
              />
            )}
            {checkDrawn && (
              <motion.path
                d="M13 20.5l4.5 4.5L28 14"
                fill="none"
                stroke="var(--c-success)"
                strokeWidth="3"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray="30"
                initial={{ strokeDashoffset: 30 }}
                animate={{ strokeDashoffset: 0 }}
                transition={{ duration: 0.4, delay: 0.2, ease: easing }}
              />
            )}
          </svg>
        </div>
      )}
    </div>
  );
}
