// 工单行：一条账本记录。左侧 2px 状态轨（不是整条竖色边），工单号等宽，问题单行截断，
// 右端状态用「方块 + 文字」，末尾一个箭头。hover 只改底色。
import { motion } from "framer-motion";
import { TICKET_STATUS_LABELS, TICKET_STATUS_COLOR } from "../../api/adapters";
import type { Ticket } from "../../api/types";
import { isReducedMotion, durations, easing } from "../../motion/tokens";
import { IconChevronRight } from "../../components/icons";

export interface TicketRowProps {
  ticket: Ticket;
  highlight?: boolean;
  shaking?: boolean;
  pending?: boolean;
  onOpen: (no: string) => void;
}

function fmtTime(v?: string): string {
  if (!v) return "—";
  const n = Number(v);
  const d = Number.isFinite(n) && n > 0 ? new Date(n * 1000) : new Date(v);
  if (Number.isNaN(d.getTime())) return "—";
  const p = (x: number) => String(x).padStart(2, "0");
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export function TicketRow({ ticket, highlight, shaking, pending, onOpen }: TicketRowProps) {
  const reduced = isReducedMotion();
  const color = TICKET_STATUS_COLOR[ticket.status] ?? "var(--ink-3)";

  return (
    <motion.li
      layout
      layoutId={`ticket-row-${ticket.ticket_no}`}
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: durations.micro / 1000, ease: easing }}
      onClick={() => onOpen(ticket.ticket_no)}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(ticket.ticket_no); } }}
      role="button"
      tabIndex={0}
      aria-label={`工单 ${ticket.ticket_no}，${TICKET_STATUS_LABELS[ticket.status]}`}
      className={`group relative grid cursor-pointer grid-cols-[2px_auto_1fr_auto] items-center gap-3 border-b border-[var(--seam)]
        px-2 py-2.5 transition-colors hover:bg-[var(--raised)]
        ${highlight ? "bg-[var(--raised)]" : ""}`}
    >
      {/* 状态轨：2px 全高的细条，是这一行唯一的有色元素 */}
      <span className="h-6 w-[2px] rounded-full" style={{ background: color }} aria-hidden />

      <span className="mono text-[12px] tracking-[0.01em] text-[var(--ink)]">{ticket.ticket_no}</span>

      <span className="min-w-0">
        <span className="block truncate text-[13px] text-[var(--ink)]">{ticket.question || "（无描述）"}</span>
        <span className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-[var(--ink-3)]">
          <span>{fmtTime(ticket.created_at)}</span>
          {ticket.team && <><span aria-hidden>·</span><span>{ticket.team}</span></>}
          {ticket.priority === "high" && (
            <><span aria-hidden>·</span><span style={{ color: "var(--hold)" }}>高优先</span></>
          )}
        </span>
      </span>

      <span className="flex shrink-0 items-center gap-2">
        {pending && (
          <motion.span
            className="block h-2.5 w-2.5 rounded-[1px] border border-[var(--accent)]"
            animate={{ opacity: [1, 0.2, 1] }}
            transition={{ duration: 0.9, repeat: Infinity }}
            aria-label="流转中"
          />
        )}
        <motion.span
          className="inline-flex items-center gap-1.5 rounded-[3px] px-1.5 py-0.5 text-[11px]"
          style={{ color, background: `color-mix(in srgb, ${color} 12%, transparent)` }}
          animate={shaking ? { x: [0, 4, -3, 2, 0] } : { x: 0 }}
          transition={{ duration: 0.45 }}
        >
          <span className="block h-1 w-1 rounded-[1px]" style={{ background: color }} aria-hidden />
          {TICKET_STATUS_LABELS[ticket.status]}
        </motion.span>
        <IconChevronRight
          size={13}
          className="text-[var(--ink-3)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--ink-2)]"
        />
      </span>
    </motion.li>
  );
}
