// 工单页：一张账本。列头固定、行等宽、状态在右端对齐；筛选是一行计数标签，不是彩色胶囊。
import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useRef, useState } from "react";
import { useChatStore } from "../chat/chatStore";
import { mockListTickets } from "../../api/mock";
import { client } from "../chat/client";
import { useSettings } from "../settings/settingsStore";
import type { Ticket, TicketHistoryEntry, TicketStatus } from "../../api/types";
import { TICKET_STATUS_LABELS } from "../../api/adapters";
import { GlobalShell } from "../../components/GlobalShell";
import { TicketRow } from "./TicketRow";
import { TicketDetailSheet } from "./TicketDetailSheet";
import { useTicketTransition } from "./useTicketTransition";
import { IconRefresh } from "../../components/icons";
import { isReducedMotion, durations } from "../../motion/tokens";

const PENDING_KEY = "qingke.pending_ticket";
const FILTERS: { value: string; label: string }[] = [
  { value: "all", label: "全部" },
  { value: "open", label: "待处理" },
  { value: "dispatched", label: "已派单" },
  { value: "resolved", label: "已解决" },
  { value: "closed", label: "已关闭" },
];

export function TicketsPage() {
  const pendingTicket = useChatStore((s) => s.pendingTicket);
  const clearPending = useChatStore((s) => s.setPendingTicket);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("all");
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailTicket, setDetailTicket] = useState<Ticket | null>(null);
  const [detailHistory, setDetailHistory] = useState<TicketHistoryEntry[] | null>(null);
  const [highlightNo, setHighlightNo] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const reduced = isReducedMotion();

  const backendMode = useSettings((s) => s.backendMode);

  const refreshDetail = useCallback((no: string) => {
    if (backendMode !== "live") return;
    void client.getTicket(no).then((full) => {
      setDetailTicket((cur) => (cur && cur.ticket_no === no ? { ...cur, ...full } : cur));
      setDetailHistory(full.history ?? []);
    }).catch(() => { /* 忽略 */ });
  }, [backendMode]);

  const { transition, pending, shaking } = useTicketTransition({ tickets, setTickets, onDone: refreshDetail });

  const load = async () => {
    setLoading(true);
    setLoadError(null);
    let t: Ticket[] = [];
    if (backendMode === "live") {
      try {
        t = await client.listTickets("all");
      } catch (e) {
        // 不再把失败吞成空列表：空列表和"接口坏了"必须能区分开
        setLoadError(e instanceof Error ? e.message : String(e));
      }
    } else {
      t = await mockListTickets();
    }
    setTickets(t);
    setLoading(false);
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
    } catch { /* 隐私模式 */ }
  };

  useEffect(() => { void load(); }, []);

  const openDetail = (no: string, opts?: { highlight?: boolean }) => {
    const t = tickets.find((x) => x.ticket_no === no);
    if (!t) return;
    setDetailTicket(t);
    setDetailHistory(t.history ?? null);
    if (opts?.highlight) setHighlightNo(no);
    setDetailOpen(true);
    refreshDetail(no);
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

  const shown = filter === "all" ? tickets : tickets.filter((t) => t.status === filter);
  const countOf = (v: string) => (v === "all" ? tickets.length : tickets.filter((t) => t.status === v).length);

  const doRefresh = () => {
    if (refreshing || loading) return;
    setRefreshing(true);
    void load().finally(() => setTimeout(() => setRefreshing(false), 260));
  };

  return (
    <GlobalShell
      title="工单"
      activeTab="tickets"
      onTab={(t) => { location.hash = `#${t}`; }}
      footerNote={`共 ${tickets.length} 张 · 待处理 ${countOf("open")}`}
      headerAction={
        <button
          type="button"
          onClick={doRefresh}
          disabled={refreshing || loading}
          className="inline-flex h-7 items-center gap-1 rounded-[6px] border border-[var(--seam)] px-2 text-[11px] text-[var(--ink-2)] transition-colors hover:border-[var(--seam-strong)] hover:text-[var(--ink)] disabled:opacity-50"
        >
          <motion.span
            className="inline-flex"
            animate={refreshing ? { rotate: 360 } : { rotate: 0 }}
            transition={refreshing ? { repeat: Infinity, duration: 0.8, ease: "linear" } : { duration: 0 }}
          >
            <IconRefresh size={12} />
          </motion.span>
          刷新
        </button>
      }
    >
      <div className="flex h-full flex-col">
        {/* 筛选：一行计数标签 */}
        <div className="flex shrink-0 items-center gap-1 overflow-x-auto border-b border-[var(--seam)] px-4 py-2 md:px-6">
          {FILTERS.map((f) => {
            const active = filter === f.value;
            return (
              <button
                key={f.value}
                type="button"
                onClick={() => setFilter(f.value)}
                className={`relative flex h-7 shrink-0 items-center gap-1.5 rounded-[5px] px-2 text-[11.5px] transition-colors
                  ${active ? "bg-[var(--raised)] text-[var(--ink)]" : "text-[var(--ink-3)] hover:text-[var(--ink-2)]"}`}
              >
                {f.label}
                <span className={`mono text-[10px] ${active ? "text-[var(--ink-2)]" : "text-[var(--ink-3)]"}`}>
                  {countOf(f.value)}
                </span>
              </button>
            );
          })}
        </div>

        {/* 列头 */}
        <div className="hidden shrink-0 grid-cols-[2px_112px_1fr_150px] gap-3 border-b border-[var(--seam)] px-4 py-1.5 md:grid md:px-6">
          <span />
          <span className="eyebrow">工单号</span>
          <span className="eyebrow">问题 / 时间</span>
          <span className="eyebrow text-right">状态</span>
        </div>

        <div className="flex-1 overflow-y-auto pb-20 md:pb-0">
          <motion.div
            key={filter}
            initial={reduced ? false : { opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: durations.micro / 1000 }}
            className="mx-auto w-full max-w-[1180px] px-0 md:px-2"
          >
            {loading ? (
              <div className="space-y-px px-4 pt-3 md:px-4">
                {[0, 1, 2, 3].map((i) => (
                  <motion.div
                    key={i}
                    className="h-[58px] border-b border-[var(--seam)]"
                    animate={{ opacity: [0.3, 0.6, 0.3] }}
                    transition={{ duration: 1.4, repeat: Infinity, delay: i * 0.1 }}
                  />
                ))}
              </div>
            ) : loadError ? (
              <div className="px-4 py-16 text-center">
                <p className="text-[13px]" style={{ color: "var(--stop)" }}>工单加载失败</p>
                <p className="mt-1 text-[11.5px] text-[var(--ink-3)]">{loadError}</p>
                <button
                  type="button"
                  onClick={doRefresh}
                  className="mt-3 inline-flex h-7 items-center gap-1 rounded-[6px] border border-[var(--seam)] px-2 text-[11px] text-[var(--ink-2)] hover:text-[var(--ink)]"
                >
                  <IconRefresh size={12} /> 重试
                </button>
              </div>
            ) : shown.length === 0 ? (
              <div className="px-4 py-16 text-center">
                <p className="text-[13px] text-[var(--ink-2)]">
                  {filter === "all" ? "还没有工单" : `没有「${TICKET_STATUS_LABELS[filter as TicketStatus] ?? filter}」的工单`}
                </p>
                <p className="mt-1 text-[11.5px] text-[var(--ink-3)]">
                  在对话里转人工，或等低置信度回答自动建单。
                </p>
              </div>
            ) : (
              <ul className="list-none">
                <AnimatePresence initial={false}>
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
          </motion.div>
        </div>
      </div>

      <TicketDetailSheet
        open={detailOpen}
        ticket={detailTicket}
        history={detailHistory}
        onClose={() => { setDetailOpen(false); setHighlightNo(null); }}
        onTransition={(no, target) => { void transition(no, target); }}
        pending={detailTicket ? pending === detailTicket.ticket_no : false}
        highlight={!!highlightNo}
      />
    </GlobalShell>
  );
}
