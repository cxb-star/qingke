// 石墨控制台外壳：桌面左侧导航轨（品牌 / 三入口 / 健康 + 设置），移动端顶部工具栏 + 底部 Tab。
// 签名动效：导航轨上的当前项由一根 2×16 的强调竖条滑动指示；内容区沿 1px 发丝线展开。
import { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { HealthPill, type HealthState } from "./ui/HealthPill";
import { SettingsSheet } from "../features/settings/SettingsSheet";
import { useSettings } from "../features/settings/settingsStore";
import { toast } from "./ui/Toast";
import { client } from "../features/chat/client";
import { isReducedMotion, durations, easing } from "../motion/tokens";
import { IconChat, IconTickets, IconLibrary, IconGear } from "./icons";

export type ShellTab = "chat" | "tickets" | "kb";

export interface GlobalShellProps {
  title: string;
  activeTab: ShellTab;
  onTab: (t: ShellTab) => void;
  children: React.ReactNode;
  headerAction?: React.ReactNode;
  /** 导航轨底部的一行摘要，如文档数 / 待处理数 */
  footerNote?: React.ReactNode;
}

const TABS: { key: ShellTab; label: string; hint: string; Icon: typeof IconChat }[] = [
  { key: "chat", label: "对话", hint: "与客户问答", Icon: IconChat },
  { key: "tickets", label: "工单", hint: "流转与追踪", Icon: IconTickets },
  { key: "kb", label: "知识库", hint: "文档与检索", Icon: IconLibrary },
];

export function GlobalShell({ title, activeTab, onTab, children, headerAction, footerNote }: GlobalShellProps) {
  const [health, setHealth] = useState<HealthState>("ok");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const channel = useSettings((s) => s.channel);
  const backendMode = useSettings((s) => s.backendMode);
  const reduced = isReducedMotion();
  const lastErrorAt = useRef(0);

  useEffect(() => {
    // Mock 模式不打网络：健康态固定 ok（设置 Sheet 会显示"纯前端（Mock）"），不轮询。
    if (backendMode !== "live") { setHealth("ok"); return; }
    let stop = false;
    const poll = async () => {
      try {
        const r = await client.health();
        if (!stop) setHealth(r.status as HealthState);
      } catch (e) {
        if (stop) return;
        setHealth("down");
        // 只在状态真正转为离线时提示一次，避免每 5 秒刷一条噪音
        const now = Date.now();
        if (now - lastErrorAt.current > 30000) {
          lastErrorAt.current = now;
          toast(e instanceof Error ? `后端连接失败：${e.message}` : "后端连接失败", "warn");
        }
      }
    };
    void poll();
    const t = setInterval(poll, 5000);
    return () => { stop = true; clearInterval(t); };
  }, [channel, backendMode]);

  return (
    <div className="flex h-full bg-[var(--ground)]">
      {/* ── 桌面导航轨 ── */}
      <aside className="hidden w-[var(--rail)] shrink-0 flex-col border-r border-[var(--seam)] md:flex">
        <div className="flex h-14 items-center gap-2.5 border-b border-[var(--seam)] px-4">
          <span className="flex h-6 w-6 items-center justify-center rounded-[6px] bg-[var(--accent)]">
            <svg width="13" height="13" viewBox="0 0 13 13" aria-hidden="true">
              <path d="M2 7.4l3.6 3.2L11 2.6" fill="none" stroke="var(--accent-ink)" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
          <span className="text-[13px] font-semibold tracking-[0.01em] text-[var(--ink)]">倾客</span>
          <span className="eyebrow ml-auto">客服台</span>
        </div>

        <nav className="flex flex-col gap-0.5 p-2" aria-label="主导航">
          {TABS.map(({ key, label, hint, Icon }) => {
            const active = activeTab === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => onTab(key)}
                aria-current={active ? "page" : undefined}
                className={`group relative flex items-center gap-2.5 rounded-[8px] px-2.5 py-2 text-left transition-colors
                  ${active ? "bg-[var(--raised)] text-[var(--ink)]" : "text-[var(--ink-2)] hover:bg-[var(--raised)] hover:text-[var(--ink)]"}`}
              >
                {active && (
                  <motion.span
                    layoutId="rail-indicator"
                    className="absolute left-0 top-1/2 h-4 w-0.5 -translate-y-1/2 rounded-full bg-[var(--accent)]"
                    transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 420, damping: 34 }}
                  />
                )}
                <Icon size={17} className={active ? "text-[var(--accent)]" : "text-[var(--ink-3)] group-hover:text-[var(--ink-2)]"} />
                <span className="flex-1 text-[13px] font-medium">{label}</span>
                <span className="text-[10px] text-[var(--ink-3)] opacity-0 transition-opacity group-hover:opacity-100">{hint}</span>
              </button>
            );
          })}
        </nav>

        <div className="mt-auto border-t border-[var(--seam)] p-3">
          {footerNote && <div className="mb-2.5 px-1 text-[11px] leading-relaxed text-[var(--ink-3)]">{footerNote}</div>}
          <div className="flex items-center gap-1.5">
            <HealthPill state={health} onClick={() => setSettingsOpen(true)} />
            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              className="ml-auto flex h-7 w-7 items-center justify-center rounded-[6px] text-[var(--ink-3)] transition-colors hover:bg-[var(--raised)] hover:text-[var(--ink-2)]"
              aria-label="设置与诊断"
            >
              <IconGear size={16} />
            </button>
          </div>
        </div>
      </aside>

      {/* ── 内容区 ── */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* 移动端工具栏 */}
        <div className="flex h-14 shrink-0 items-center gap-2 border-b border-[var(--seam)] px-3 md:hidden">
          <span className="flex h-6 w-6 items-center justify-center rounded-[6px] bg-[var(--accent)]">
            <svg width="13" height="13" viewBox="0 0 13 13" aria-hidden="true">
              <path d="M2 7.4l3.6 3.2L11 2.6" fill="none" stroke="var(--accent-ink)" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
          <span className="text-[13px] font-semibold text-[var(--ink)]">{title}</span>
          <div className="ml-auto flex items-center gap-1.5">
            {headerAction}
            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              className="flex h-7 w-7 items-center justify-center rounded-[6px] text-[var(--ink-3)]"
              aria-label="设置与诊断"
            >
              <IconGear size={16} />
            </button>
          </div>
        </div>

        {/* 桌面端页头：标题 + 该页专属动作 */}
        <div className="hidden h-14 shrink-0 items-center gap-3 border-b border-[var(--seam)] px-6 md:flex">
          <h1 className="text-[13px] font-semibold text-[var(--ink)]">{title}</h1>
          <div className="ml-auto flex items-center gap-2">{headerAction}</div>
        </div>

        <motion.div
          className="relative flex-1 overflow-hidden"
          initial={reduced ? false : { clipPath: "inset(0 100% 0 0)" }}
          animate={{ clipPath: "inset(0 0% 0 0)" }}
          transition={{ duration: durations.macro / 1000, ease: easing }}
        >
          {children}
        </motion.div>

        {/* 移动端底部 Tab */}
        <nav className="flex shrink-0 border-t border-[var(--seam)] bg-[var(--panel)] md:hidden" aria-label="主导航">
          {TABS.map(({ key, label, Icon }) => {
            const active = activeTab === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => onTab(key)}
                aria-current={active ? "page" : undefined}
                className="relative flex flex-1 flex-col items-center gap-0.5 py-2 text-[10px] font-medium"
                style={{ color: active ? "var(--accent)" : "var(--ink-3)" }}
              >
                {active && (
                  <motion.span
                    layoutId="mobile-tab"
                    className="absolute top-0 h-0.5 w-7 rounded-full bg-[var(--accent)]"
                    transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 420, damping: 34 }}
                  />
                )}
                <Icon size={18} />
                {label}
              </button>
            );
          })}
        </nav>
      </div>

      <SettingsSheet open={settingsOpen} onClose={() => setSettingsOpen(false)} health={health} />
    </div>
  );
}
