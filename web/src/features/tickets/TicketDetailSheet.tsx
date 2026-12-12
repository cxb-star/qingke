// 工单详情：一张「交接单」。顶部是身份区（工单号 / 来源团队 / 时间），中间是状态轨与主操作，
// 下方是流转记录时间线——新的一行从发丝线处推开，而不是弹出。
import { motion } from "framer-motion";
import { Sheet } from "../../components/ui/Sheet";
import { TicketStepper } from "./TicketStepper";
import { TICKET_STATUS_LABELS, TICKET_STATUS_COLOR } from "../../api/adapters";
import type { Ticket, TicketHistoryEntry, TicketStatus } from "../../api/types";
import { isReducedMotion, durations, easing } from "../../motion/tokens";
import { IconChevronRight } from "../../components/icons";

export interface TicketDetailSheetProps {
  open: boolean;
  ticket: Ticket | null;
  history?: TicketHistoryEntry[] | null;
  onClose: () => void;
  onTransition: (no: string, target: TicketStatus) => void;
  pending?: boolean;
  highlight?: boolean;
}

function fmtTime(at: number): string {
  const d = new Date(at * 1000);
  if (Number.isNaN(d.getTime())) return "";
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export function TicketDetailSheet({ open, ticket, history, onClose, onTransition, pending }: TicketDetailSheetProps) {
  const reduced = isReducedMotion();
  const next = (() => {
    if (!ticket) return null;
    const i = TICKET_STATUSES_SAFE.indexOf(ticket.status);
    return i >= 0 && i < TICKET_STATUSES_SAFE.length - 1 ? TICKET_STATUSES_SAFE[i + 1] : null;
  })();
  const color = ticket ? TICKET_STATUS_COLOR[ticket.status] : "var(--ink-3)";

  return (
    <Sheet open={open} onClose={onClose} title={ticket ? `工单 ${ticket.ticket_no}` : "工单"}>
      {ticket && (
        <div>
          {/* 身份区 */}
          <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--seam)] pb-3">
            <div className="min-w-0">
              <div className="mono text-[13px] tracking-[0.01em] text-[var(--ink)]">{ticket.ticket_no}</div>
              <div className="mt-0.5 truncate text-[13px] text-[var(--ink-2)]">{ticket.question}</div>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-[var(--ink-3)]">
              {ticket.team && <span>{ticket.team}</span>}
              {ticket.created_at && <span className="mono">{fmtTime(Number(ticket.created_at))}</span>}
              <span className="inline-flex items-center gap-1.5" style={{ color }}>
                <span className="block h-1.5 w-1.5 rounded-[1px]" style={{ background: color }} aria-hidden />
                {TICKET_STATUS_LABELS[ticket.status]}
              </span>
            </div>
          </div>

          {/* 状态轨 */}
          <div className="mt-4">
            <TicketStepper current={ticket.status} pending={pending} onPick={(s) => onTransition(ticket.ticket_no, s)} />
          </div>

          {/* 主操作 */}
          <div className="mt-4 flex items-center gap-3">
            {next ? (
              <button
                type="button"
                onClick={() => onTransition(ticket.ticket_no, next)}
                disabled={pending}
                className="inline-flex h-9 items-center gap-1.5 rounded-[6px] bg-[var(--accent)] px-3.5 text-[12.5px] font-medium text-[var(--accent-ink)] transition-[filter] hover:brightness-110 disabled:opacity-50"
              >
                {pending ? "流转中…" : `流转到 ${TICKET_STATUS_LABELS[next]}`}
                {!pending && <IconChevronRight size={13} />}
              </button>
            ) : (
              <span className="text-[12px] text-[var(--ink-3)]">该工单已在终态</span>
            )}
            <button
              type="button"
              onClick={onClose}
              className="h-9 rounded-[6px] border border-[var(--seam)] px-3 text-[12.5px] text-[var(--ink-2)] transition-colors hover:border-[var(--seam-strong)] hover:text-[var(--ink)]"
            >
              关闭
            </button>
          </div>

          {/* 时间线 */}
          <div className="mt-6">
            <div className="eyebrow mb-2">流转记录</div>
            {history && history.length > 0 ? (
              <ol className="relative">
                {history.map((h, i) => {
                  const last = i === history.length - 1;
                  const label = TICKET_STATUS_LABELS[h.status as TicketStatus] ?? String(h.status);
                  const hc = TICKET_STATUS_COLOR[h.status as TicketStatus] ?? "var(--ink-3)";
                  return (
                    <motion.li
                      key={`${h.status}-${h.at}-${i}`}
                      initial={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: durations.micro / 1000, ease: easing }}
                      className="relative grid grid-cols-[14px_1fr_auto] items-center gap-2 border-t border-[var(--seam)] py-2 first:border-t-0"
                    >
                      <span className="relative flex h-full items-center justify-center">
                        <span className="absolute inset-y-0 w-px bg-[var(--seam)]" aria-hidden />
                        <span
                          className={`relative block rounded-[1px] ${last ? "h-2 w-2" : "h-1.5 w-1.5"}`}
                          style={{ background: hc }}
                          aria-hidden
                        />
                      </span>
                      <span className={`text-[12.5px] ${last ? "font-medium text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
                        {label}
                      </span>
                      <span className="mono text-[11px] text-[var(--ink-3)]">{fmtTime(h.at)}</span>
                    </motion.li>
                  );
                })}
              </ol>
            ) : (
              <p className="text-[12px] text-[var(--ink-3)]">暂无流转记录</p>
            )}
          </div>
        </div>
      )}
    </Sheet>
  );
}

const TICKET_STATUSES_SAFE: TicketStatus[] = ["open", "dispatched", "resolved", "closed"];
