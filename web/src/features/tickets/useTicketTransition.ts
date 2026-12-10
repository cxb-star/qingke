// 职责：工单状态流转 hook。乐观更新（UI 立即变 + 行内微型 loading）→ POST → 失败回滚 + 抖动 + Toast（含"重试"）。
// 依赖 mockTransitionTicket（无后端）；真实路径走 client.transitionTicket。
import { useCallback, useState } from "react";
import { mockTransitionTicket } from "../../api/mock";
import type { Ticket, TicketStatus } from "../../api/types";
import { TICKET_STATUSES } from "../../api/adapters";
import { toast } from "../../components/ui/Toast";

interface UseTicketTransitionOpts {
  tickets: Ticket[];
  setTickets: (updater: (prev: Ticket[]) => Ticket[]) => void;
}

export function useTicketTransition({ tickets, setTickets }: UseTicketTransitionOpts) {
  const [pending, setPending] = useState<string | null>(null);
  const [shaking, setShaking] = useState<string | null>(null);

  const nextStatus = (t: Ticket): TicketStatus | null => {
    const idx = TICKET_STATUSES.indexOf(t.status);
    if (idx < 0 || idx >= TICKET_STATUSES.length - 1) return null;
    return TICKET_STATUSES[idx + 1];
  };

  const transition = useCallback(
    async (no: string, target: TicketStatus) => {
      const before = tickets.find((t) => t.ticket_no === no);
      if (!before) return;
      // 乐观：立即改
      setTickets((prev) => prev.map((t) => (t.ticket_no === no ? { ...t, status: target } : t)));
      setPending(no);
      try {
        await mockTransitionTicket(no, target);
        setPending(null);
        if (target === "closed") toast(`工单 ${no} 已关闭`, "success");
      } catch (e) {
        // 回滚 + 抖动 + Toast
        setTickets((prev) => prev.map((t) => (t.ticket_no === no ? { ...t, status: before.status } : t)));
        setPending(null);
        setShaking(no);
        setTimeout(() => setShaking(null), 600);
        toast(`流转失败，已回滚`, "error");
      }
    },
    [tickets, setTickets],
  );

  return { nextStatus, transition, pending, shaking };
}
