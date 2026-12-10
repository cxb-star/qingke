// 职责：第 1 次交付的验收面。展示 5 态按钮、可拖拽 Sheet（含落定编排：标题上移 → count-up → 环形绘制 → 列表入场 → 主按钮弹出）、Toast 堆叠。
// 三条肉眼可验：按钮 5 态 / Sheet 拖拽跟手+速度判断 / reduced-motion 降级。
import { useEffect, useRef, useState } from "react";
import { motion, useInView } from "framer-motion";
import { Button, type ButtonState } from "./components/ui/Button";
import { Sheet } from "./components/ui/Sheet";
import { Toaster, toast } from "./components/ui/Toast";
import { springs, durations, staggerDelay, isReducedMotion } from "./motion/tokens";
import { createApiClient } from "./api/client";
import { mockHealth, mockListTickets } from "./api/mock";

// ---- 数字 count-up（easeOutExpo，600ms，tabular-nums 防跳位）----
function CountUp({ value }: { value: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true, margin: "0px" });
  const [display, setDisplay] = useState(0);
  useEffect(() => {
    if (!inView) return;
    let raf = 0;
    const start = performance.now();
    const D = 600;
    const tick = (now: number) => {
      const p = Math.min(1, (now - start) / D);
      const eased = 1 - Math.pow(2, -10 * p); // easeOutExpo
      setDisplay(Math.round(value * eased * 100) / 100);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [inView, value]);
  return (
    <span ref={ref} className="tabular-nums" style={{ fontVariantNumeric: "tabular-nums" }}>
      {display}
    </span>
  );
}

// ---- 环形进度（stroke-dashoffset 从 0 绘制到目标值）----
function Ring({ pct, color = "var(--c-primary)" }: { pct: number; color?: string }) {
  const R = 34;
  const C = 2 * Math.PI * R;
  return (
    <div className="relative h-20 w-20">
      <svg width="80" height="80" className="-rotate-90">
        <circle cx="40" cy="40" r={R} fill="none" stroke="var(--surface-2)" strokeWidth="6" />
        <motion.circle
          cx="40" cy="40" r={R} fill="none"
          stroke={color} strokeWidth="6" strokeLinecap="round"
          strokeDasharray={C}
          initial={{ strokeDashoffset: C }}
          animate={{ strokeDashoffset: C * (1 - pct) }}
          transition={{ duration: durations.macro, ease: "easeOut" }}
        />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center text-sm font-semibold">
        <CountUp value={Math.round(pct * 100)} />%
      </div>
    </div>
  );
}

export function DemoPage() {
  const [btnState, setBtnState] = useState<ButtonState>("idle");
  const [sheetOpen, setSheetOpen] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">("dark");
  const client = createApiClient({
    onUnauthorized: () => toast("鉴权失效，请重新登录", "error"),
    onRateLimited: () => toast("请求过快，已退避", "warn"),
  });

  const runButtonSequence = async () => {
    setBtnState("loading");
    await new Promise((r) => setTimeout(r, 900));
    setBtnState("success");
    await new Promise((r) => setTimeout(r, 700));
    setBtnState("idle");
  };

  const triggerError = async () => {
    setBtnState("error");
    await new Promise((r) => setTimeout(r, 900));
    setBtnState("idle");
  };

  const openSheet = async () => {
    setSheetOpen(true);
    // 演示 mock 数据进入 Sheet
    void (async () => {
      const tickets = await mockListTickets();
      const health = await mockHealth();
      if (health !== "ok") toast(`健康状态：${health}`, "warn");
      console.log("[demo] tickets:", tickets, "health:", health);
    })();
  };

  return (
    <div data-theme={theme} className="min-h-screen p-6 md:p-10" style={{ background: "var(--bg)" }}>
      <Toaster />
      <div className="mx-auto max-w-xl">
        <header className="mb-8 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">倾客 · 动效系统 Demo</h1>
            <p className="text-sm text-[var(--text-2)]">第 1 次交付验收面 · 按钮 5 态 / Sheet 拖拽 / Toast / reduced-motion</p>
          </div>
          <Button variant="ghost" onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}>
            {theme === "dark" ? "亮色" : "暗色"}
          </Button>
        </header>

        {/* 1. 按钮 5 态 */}
        <section className="mb-8">
          <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-[var(--text-2)]">按钮 5 态</h3>
          <div className="flex flex-wrap gap-3">
            <Button state={btnState} onSettled={() => {}} onClick={runButtonSequence}>
              发送消息
            </Button>
            <Button state={btnState} variant="ghost" onClick={triggerError}>
              触发错误
            </Button>
            <Button variant="ghost" onClick={() => toast("信息通知", "info")}>Toast info</Button>
            <Button variant="ghost" onClick={() => toast("保存成功", "success")}>Toast success</Button>
            <Button variant="ghost" onClick={() => toast("网络异常，重试", "error")}>Toast error</Button>
          </div>
          <p className="mt-2 text-xs text-[var(--text-2)]">
            按 100ms 内有反馈：hover 上浮 1px → pressed scale 0.96（spring.snappy）→ loading 宽度不跳 → success ✓ 形变 / error ✕ + 2 次衰减抖动
          </p>
        </section>

        {/* 2. Sheet */}
        <section className="mb-8">
          <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-[var(--text-2)]">弹出面板（移动端可拖拽关闭）</h3>
          <Button onClick={openSheet}>打开工单诊断 Sheet</Button>
        </section>

        <Sheet open={sheetOpen} onClose={() => setSheetOpen(false)} title="工单诊断">
          {/* 落定编排：1 标题（已内置）→ 2 count-up → 3 环形绘制 → 4 列表入场 → 5 主按钮弹出 */}
          <div className="flex items-center gap-6">
            <Ring pct={0.93} />
            <div>
              <p className="text-sm text-[var(--text-2)]">置信度</p>
              <p className="text-2xl font-bold"><CountUp value={93} />%</p>
              <p className="text-xs text-[var(--text-2)]">open 工单数：<CountUp value={3} /></p>
            </div>
          </div>
          <ul className="mt-5 space-y-2">
            {["policy/faq.md#refund", "kb/2026/order.md"].map((src, i) => (
              <motion.li
                key={src}
                initial={{ opacity: 0, x: isReducedMotion() ? 0 : 12 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: staggerDelay(i), type: "spring", ...springs.snappy }}
                className="rounded-lg bg-[var(--surface-2)] px-3 py-2 text-sm"
              >
                {src}
              </motion.li>
            ))}
          </ul>
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: staggerDelay(3), type: "spring", ...springs.snappy }}
            className="mt-5"
          >
            <Button className="w-full" onClick={() => { toast("已转人工", "success"); }}>转人工工单</Button>
          </motion.div>
        </Sheet>

        {/* 隐藏：api client 仅用于演示 401 映射路径（实际走 mock，不触发网络） */}
        <span className="hidden">{String(!!client.chat)}</span>
      </div>
    </div>
  );
}

