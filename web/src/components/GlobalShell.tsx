// 职责：全局壳层。顶栏（健康胶囊 + 设置入口 + 标题）+ 移动端底部 Tab / 桌面端左右分栏导航。
// 健康状态：轮询 mockHealth（5s 间隔），驱动 HealthPill 三态；点胶囊展开 SettingsSheet。
import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { HealthPill, type HealthState } from "./ui/HealthPill";
import { SettingsSheet } from "../features/settings/SettingsSheet";
import { useSettings } from "../features/settings/settingsStore";
import { toast } from "./ui/Toast";
import { client } from "../features/chat/client";
import { isReducedMotion } from "../motion/tokens";

export type ShellTab = "chat" | "tickets" | "kb";

export interface GlobalShellProps {
  title: string;
  /** 当前激活的 tab（chat / tickets / kb） */
  activeTab: ShellTab;
  onTab: (t: ShellTab) => void;
  children: React.ReactNode;
  /** 顶栏右侧额外动作（如清空对话），紧跟在健康胶囊前 */
  headerAction?: React.ReactNode;
}

const TABS: { key: ShellTab; label: string; icon: React.ReactNode }[] = [
  {
    key: "chat",
    label: "对话",
    icon: (
      <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M4 5h12v9H8l-4 3z" />
      </svg>
    ),
  },
  {
    key: "tickets",
    label: "工单",
    icon: (
      <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <rect x="4" y="4" width="12" height="12" rx="2" />
        <path d="M8 8h4M8 11h4" />
      </svg>
    ),
  },
  {
    key: "kb",
    label: "知识库",
    icon: (
      <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M4 4h12v12H4z" />
        <path d="M4 8h12M8 8v8" />
      </svg>
    ),
  },
];

export function GlobalShell({ title, activeTab, onTab, children, headerAction }: GlobalShellProps) {
  
  const [health, setHealth] = useState<HealthState>("ok");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const channel = useSettings((s) => s.channel);

  // 轮询健康（5s），驱动胶囊三态；401/429 走 client 回调
  useEffect(() => {
    let stop = false;
    const poll = async () => {
      try {
        const r = await client.health();
        if (!stop) setHealth(r.status as HealthState);
      } catch (e) {
        if (!stop) {
          setHealth("down");
          // 401 重鉴权失败 / 5xx：呈现一次诊断提示（可关闭），避免静默离线
          const msg = e instanceof Error ? e.message : "服务异常";
          if (msg.includes("401") || msg.includes("鉴权") || msg.includes("5")) {
            toast(`健康检查失败：${msg}`, "warn");
          }
        }
      }
    };
    void 0;
    void poll();
    const t = setInterval(poll, 5000);
    return () => { stop = true; clearInterval(t); };
  }, [channel]);

  return (
    <div className="flex h-full flex-col">
      {/* 顶栏 */}
      <div className="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface)] px-4 py-2.5">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-[var(--text)]">{title}</span>
          {/* 桌面端左右分栏导航 */}
          <nav className="ml-4 hidden items-center gap-1 md:flex">
            {TABS.map((t) => (
              <button
                key={t.key}
                type="button"
                onClick={() => onTab(t.key)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors
                  ${activeTab === t.key ? "bg-[var(--c-primary)] text-white" : "text-[var(--text-2)] hover:bg-[var(--surface-2)]"}`}
              >
                {t.label}
              </button>
            ))}
          </nav>
        </div>
        <div className="flex items-center gap-2">
          {headerAction}
          <HealthPill state={health} onClick={() => setSettingsOpen(true)} />
          <motion.button
            type="button"
            onClick={() => setSettingsOpen(true)}
            className="rounded-full p-1.5 text-[var(--text-2)] hover:bg-[var(--surface-2)]"
            whileTap={{ scale: 0.9, transition: { type: "spring", stiffness: 420, damping: 32 } }}
            aria-label="设置"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
              <circle cx="8" cy="8" r="2" />
              <path d="M8 1v2M8 13v2M1 8h2M13 8h2M2.9 2.9l1.4 1.4M11.7 11.7l1.4 1.4M13.1 2.9l-1.4 1.4M4.3 11.7l-1.4 1.4" />
            </svg>
          </motion.button>
        </div>
      </div>

      {/* 内容 */}
      <div className="flex-1 overflow-hidden">{children}</div>

      {/* 移动端底部 Tab */}
      <nav className="flex border-t border-[var(--border)] bg-[var(--surface)] md:hidden">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => onTab(t.key)}
            className="relative flex flex-1 flex-col items-center gap-0.5 py-2 text-[11px] font-medium"
            style={{ color: activeTab === t.key ? "var(--c-primary)" : "var(--text-2)" }}
          >
            {activeTab === t.key && (
              <motion.span
                layoutId="mobile-tab"
                className="absolute -top-px h-0.5 w-8 rounded"
                style={{ background: "var(--c-primary)" }}
              />
            )}
            {t.icon}
            {t.label}
          </button>
        ))}
      </nav>

      <SettingsSheet open={settingsOpen} onClose={() => setSettingsOpen(false)} health={health} />
    </div>
  );
}
