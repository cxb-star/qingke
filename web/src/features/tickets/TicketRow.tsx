// 职责：工单行。layout 增删重排自然让位；高亮闪烁一次（共享元素转场落点）；
// 失败回滚横向抖动；行内微型 loading（pending 时指示点微转）。
import { motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { TICKET_STATUS_LABELS } from "../../api/adapters";
import type { Ticket } from "../../api/types";
import { springs, isReducedMotion } from "../../motion/tokens";

export interface TicketRowProps {
  ticket: Ticket;
  highlight?: boolean;
  shaking?: boolean;
  pending?: boolean;
  onOpen: (no: string) => void;
}

export function TicketRow({ ticket, highlight, shaking, pending, onOpen }: TicketRowProps) {
  const reduced = isReducedMotion();
  const [flash, setFlash] = useState(false);
  const done = useRef(false);

  useEffect(() => {
    if (highlight && !done.current) {
      done.current = true;
      setFlash(true);
      const t = setTimeout(() => setFlash(false), 600);
      return () => clearTimeout(t);
    }
  }, [highlight]);

  return (
    <motion.li
      layout
      layoutId={`ticket-row-${ticket.ticket_no}`}
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ layout: { type: "spring", ...springs.soft }, opacity: { duration: 0.22 } }}
      className={`list-none rounded-xl bg-[var(--surface)] px-4 py-3 shadow-[var(--shadow-1)]
        transition-shadow
        ${flash ? "ring-2 ring-[var(--c-primary)]" : "ring-1 ring-[var(--border)]"}`}
      style={{ boxShadow: flash ? "0 0 0 2px var(--c-primary)" : undefined }}
      onClick={() => onOpen(ticket.ticket_no)}
      role="button"
      tabIndex={0}
      aria-label={`工单 ${ticket.ticket_no}，${TICKET_STATUS_LABELS[ticket.status]}`}
      onKeyDown={(e) => e.key === "Enter" && onOpen(ticket.ticket_no)}
    >
      <div className="flex items-center gap-3">
        <span className="font-mono text-sm text-[var(--text)]">{ticket.ticket_no}</span>
        <span className="flex-1 truncate text-sm text-[var(--text-2)]">{ticket.question}</span>
        {pending && (
          <motion.span
            className="inline-block h-3 w-3 rounded-full border-2 border-[var(--c-primary)]/40 border-t-[var(--c-primary)]"
            animate={{ rotate: 360 }}
            transition={{ repeat: Infinity, duration: 0.7, ease: "linear" }}
            aria-label="流转中"
          />
        )}
        {shaking && (
          <motion.span
            initial={{ x: 0 }}
            animate={{ x: [0, 6, -4, 2, 0] }}
            transition={{ duration: 0.5 }}
            className="inline-block h-2 w-2 rounded-full bg-[var(--c-danger)]"
            aria-hidden
          />
        )}
        <span
          className="rounded-full px-2 py-0.5 text-xs"
          style={{
            background: "var(--surface-2)",
            color:
              ticket.status === "open" ? "var(--c-warn)"
              : ticket.status === "closed" ? "var(--text-2)"
              : "var(--c-success)",
          }}
        >
          {TICKET_STATUS_LABELS[ticket.status]}
        </span>
      </div>
    </motion.li>
  );
}
