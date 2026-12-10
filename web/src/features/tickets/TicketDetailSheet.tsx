// 职责：工单详情 Bottom Sheet（桌面端 Dialog）。步进条 + 乐观流转 + 完成态对勾。
// 落定编排：标题（Sheet 内置）→ 工单号 + 状态 → 步进条入场 → 主按钮。
import { motion } from "framer-motion";
import { Sheet } from "../../components/ui/Sheet";
import { TicketStepper } from "./TicketStepper";
import { CountUp } from "../../components/ui/CountUp";
import { Button } from "../../components/ui/Button";
import { TICKET_STATUS_LABELS } from "../../api/adapters";
import type { Ticket, TicketStatus } from "../../api/types";
import { springs, staggerDelay, isReducedMotion } from "../../motion/tokens";

export interface TicketDetailSheetProps {
  open: boolean;
  ticket: Ticket | null;
  onClose: () => void;
  onTransition: (no: string, target: TicketStatus) => void;
  pending?: boolean;
  /** 来自对话页的"查看工单"高亮 */
  highlight?: boolean;
}

export function TicketDetailSheet({ open, ticket, onClose, onTransition, pending, highlight }: TicketDetailSheetProps) {
  const reduced = isReducedMotion();
  const next = (() => {
    if (!ticket) return null;
    const all: TicketStatus[] = (Object.keys(TICKET_STATUS_LABELS) as TicketStatus[]);
    const i = all.indexOf(ticket.status);
    return i >= 0 && i < all.length - 1 ? all[i + 1] : null;
  })();

  return (
    <Sheet open={open} onClose={onClose} title={ticket ? `工单 ${ticket.ticket_no}` : "工单"}>
      {ticket && (
        <div>
          {/* 工单号 + 当前状态 + 高亮 */}
          <motion.div
            initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.12 }}
            className="mb-4 flex items-center justify-between rounded-xl bg-[var(--surface-2)] px-3 py-2.5"
          >
            <div>
              <div className="font-mono text-sm text-[var(--text)]">{ticket.ticket_no}</div>
              <div className="text-xs text-[var(--text-2)]">{ticket.question}</div>
            </div>
            <div className="text-right">
              <div className="text-xs text-[var(--text-2)]">当前状态</div>
              <div className="text-sm font-semibold" style={{ color: ticket.status === "open" ? "var(--c-warn)" : "var(--c-success)" }}>
                {TICKET_STATUS_LABELS[ticket.status]}
              </div>
            </div>
          </motion.div>

          {/* 步进条 */}
          <motion.div
            initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: reduced ? 0 : staggerDelay(1), duration: 0.22 }}
          >
            <TicketStepper
              current={ticket.status}
              pending={pending}
              onPick={(s) => onTransition(ticket.ticket_no, s)}
            />
          </motion.div>

          {/* 主按钮：最后一档才弹出 */}
          {next && (
            <motion.div
              initial={reduced ? { opacity: 0 } : { opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: reduced ? 0 : staggerDelay(2), type: "spring", ...springs.snappy }}
              className="mt-5"
            >
              <Button className="w-full" onClick={() => onTransition(ticket.ticket_no, next)} state={pending ? "loading" : "idle"}>
                流转到「{TICKET_STATUS_LABELS[next]}」
              </Button>
            </motion.div>
          )}
          {ticket.status === "closed" && (
            <p className="mt-4 text-center text-xs text-[var(--text-2)]">
              本工单已完成全流程
            </p>
          )}
        </div>
      )}
    </Sheet>
  );
}
