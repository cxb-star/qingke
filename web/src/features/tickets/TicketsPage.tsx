// 职责：工单页。列表（layout 增删重排）+ 状态筛选 + 详情 Bottom Sheet + 下拉刷新
// + 共享元素转场落点（sessionStorage pendingTicket → 打开详情 + 高亮闪烁一次）+ 乐观流转。
// 顶栏 / 健康胶囊 / Tab 由 GlobalShell 提供；本页只管内容。
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { useChatStore } from "../chat/chatStore";
import { mockListTickets } from "../../api/mock";
import { client } from "../chat/client";
import { useSettings } from "../settings/settingsStore";
import type { Ticket, TicketStatus } from "../../api/types";
import { GlobalShell } from "../../components/GlobalShell";
import { Skeleton } from "../../components/ui/Skeleton";
import { EmptyState } from "../../components/ui/EmptyState";
import { Segmented } from "../../components/ui/Segmented";
import { TicketRow } from "./TicketRow";
import { TicketDetailSheet } from "./TicketDetailSheet";
import { useTicketTransition } from "./useTicketTransition";

const SEG = [
  { value: "all", label: "全部" },
  { value: "open", label: "待处理" },
  { value: "in_progress", label: "处理中" },
  { value: "resolved", label: "已解决" },
];
const PENDING_KEY = "qingke.pending_ticket";

export function TicketsPage() {
  const pendingTicket = useChatStore((s) => s.pendingTicket);
  const clearPending = useChatStore((s) => s.setPendingTicket);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("all");
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailTicket, setDetailTicket] = useState<Ticket | null>(null);
  const [highlightNo, setHighlightNo] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const { transition, pending, shaking } = useTicketTransition({ tickets, setTickets });

  const backendMode = useSettings((s) => s.backendMode);
  const load = async () => {
    setLoading(true);
    const t = backendMode === "live"
      ? await client.listTickets().catch(() => [] as Ticket[])
      : await mockListTickets();
    setTickets(t);
    setLoading(false);
    // 跨页 pending（sessionStorage）：列表加载完才消费
    try {
      const saved = sessionStorage.getItem(PENDING_KEY);
      if (saved) {
        const found = t.find((x) => x.ticket_no === saved);
        if (found) {
          setDetailTicket(found);
          setHighlightNo(saved);
          setDetailOpen(true);
          sessionStorage.removeItem(PENDING_KEY);
        }
      }
    } catch { /* 隐私模式忽略 */ }
  };

  useEffect(() => { void load(); }, []);

  const openDetail = (no: string, opts?: { highlight?: boolean }) => {
    const t = tickets.find((x) => x.ticket_no === no);
    if (!t) return;
    setDetailTicket(t);
    if (opts?.highlight) setHighlightNo(no);
    setDetailOpen(true);
  };

  const memPendingHandled = useRef(false);
  useEffect(() => {
    if (!pendingTicket || memPendingHandled.current) return;
    memPendingHandled.current = true;
    const found = tickets.find((t) => t.ticket_no === pendingTicket);
    if (found) openDetail(found.ticket_no, { highlight: true });
    clearPending(null);
  }, [pendingTicket, tickets, clearPending]);

  useEffect(() => {
    if (!detailTicket) return;
    const fresh = tickets.find((x) => x.ticket_no === detailTicket.ticket_no);
    if (fresh && fresh.status !== detailTicket.status) setDetailTicket(fresh);
  }, [tickets, detailTicket]);

  const doTransition = (no: string, target: TicketStatus) => {
    void transition(no, target);
  };

  const shown = filter === "all" ? tickets : tickets.filter((t) => t.status === filter);

  const pullRef = useRef(0);
  const onTouchStart = () => { pullRef.current = 0; };
  const onPull = (dy: number) => { pullRef.current = dy; };
  const onRelease = () => {
    if (pullRef.current > 80 && !refreshing && !loading) {
      setRefreshing(true);
      setTimeout(() => { void load(); setRefreshing(false); }, 600);
    }
  };

  return (
    <GlobalShell title="工单" activeTab="tickets" onTab={(t) => { location.hash = t === "tickets" ? "#tickets" : "#chat"; }}>
      <div className="flex h-full flex-col">
        <div
          className="flex-1 overflow-y-auto pb-16 md:pb-0"
          onTouchStart={onTouchStart}
          onTouchMove={(e) => {
            const el = e.currentTarget;
            if (el.scrollTop <= 0) onPull(e.touches[0].clientY - el.getBoundingClientRect().top);
          }}
          onTouchEnd={onRelease}
        >
          <div className="mx-auto max-w-3xl p-4">
            <Segmented
              options={SEG}
              value={filter}
              onChange={setFilter}
              className="mb-4 w-full [&>*]:flex-1"
            />

            <div className="mb-3 flex h-5 items-center justify-center">
              {refreshing && !loading && (
                <motion.div
                  initial={{ opacity: 0, rotate: 0 }}
                  animate={{ opacity: 1, rotate: 360 }}
                  transition={{ rotate: { repeat: Infinity, duration: 0.7, ease: "linear" } }}
                  className="h-4 w-4 rounded-full border-2 border-[var(--c-primary)]/30 border-t-[var(--c-primary)]"
                />
              )}
            </div>

            {loading ? (
              <Skeleton variant="list" lines={4} />
            ) : shown.length === 0 ? (
              <EmptyState variant="empty" title="暂无工单" description="当前筛选条件下没有匹配的工单" />
            ) : (
              <ul className="space-y-2">
                <AnimatePresence>
                  {shown.map((t) => (
                    <TicketRow
                      key={t.ticket_no}
                      ticket={t}
                      highlight={t.ticket_no === highlightNo}
                      shaking={shaking === t.ticket_no}
                      pending={pending === t.ticket_no}
                      onOpen={(no) => openDetail(no)}
                    />
                  ))}
                </AnimatePresence>
              </ul>
            )}

            {tickets.length > 80 && shown.length === tickets.length && (
              <p className="mt-4 text-center text-xs text-[var(--text-2)]">已加载全部 {tickets.length} 条</p>
            )}
          </div>
        </div>

        <TicketDetailSheet
          open={detailOpen}
          ticket={detailTicket}
          onClose={() => { setDetailOpen(false); setHighlightNo(null); }}
          onTransition={doTransition}
          pending={detailTicket ? pending === detailTicket.ticket_no : false}
          highlight={!!highlightNo}
        />
      </div>
    </GlobalShell>
  );
}
