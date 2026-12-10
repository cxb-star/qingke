// 职责：组件库故事页。每个组件一个 section，展示全部状态变体 + 可交互演示。
// 路由入口：http://localhost:5173/story
import { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Button, type ButtonState } from "./components/ui/Button";
import { Sheet } from "./components/ui/Sheet";
import { Toaster, toast } from "./components/ui/Toast";
import { CountUp } from "./components/ui/CountUp";
import { Ring } from "./components/ui/Ring";
import { Segmented, type SegmentedOption } from "./components/ui/Segmented";
import { Skeleton } from "./components/ui/Skeleton";
import { EmptyState } from "./components/ui/EmptyState";
import { springs, staggerDelay, durations } from "./motion/tokens";

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="mb-10">
      <h2 className="mb-1 text-sm font-semibold text-[var(--text)]">{title}</h2>
      {hint && <p className="mb-4 text-xs text-[var(--text-2)]">{hint}</p>}
      <div className="space-y-4">{children}</div>
    </section>
  );
}

function Panel({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={`rounded-2xl bg-[var(--surface)] p-5 shadow-[var(--shadow-1)] ${className}`}>
      {children}
    </div>
  );
}

export function StoryPage() {
  // Button 5 态
  const [btnState, setBtnState] = useState<ButtonState>("idle");
  const [btnError, setBtnError] = useState<ButtonState>("idle");
  const runBtn = async () => {
    setBtnState("loading");
    await new Promise((r) => setTimeout(r, 900));
    setBtnState("success");
    await new Promise((r) => setTimeout(r, 700));
    setBtnState("idle");
  };
  const triggerErr = async () => {
    setBtnError("error");
    await new Promise((r) => setTimeout(r, 900));
    setBtnError("idle");
  };

  // Sheet
  const [sheet, setSheet] = useState(false);

  // Toast
  const pushToasts = () => {
    toast("信息通知", "info");
    setTimeout(() => toast("保存成功", "success"), 300);
    setTimeout(() => toast("网络异常", "error"), 600);
  };

  // Segmented
  const segOptions: SegmentedOption[] = [
    { value: "open", label: "全部" },
    { value: "assigned", label: "已派单" },
    { value: "in_progress", label: "处理中", disabled: false },
    { value: "resolved", label: "已解决" },
    { value: "closed", label: "已关闭" },
  ];
  const [seg, setSeg] = useState("open");

  // Skeleton / Empty
  const [skelVisible, setSkelVisible] = useState(true);
  const [emptyVariant, setEmptyVariant] = useState<Parameters<typeof EmptyState>[0]["variant"]>("empty");

  // Ring + CountUp
  const [ringPct, setRingPct] = useState(0.93);

  return (
    <div className="min-h-screen bg-[var(--bg)] p-6 md:p-10">
      <Toaster />
      <div className="mx-auto max-w-2xl">
        <header className="mb-8">
          <h1 className="text-2xl font-bold">倾客 · 组件库故事页</h1>
          <p className="text-sm text-[var(--text-2)]">第 2 次交付：每个组件可复用、受控、全状态可验</p>
        </header>

        {/* 1. Button 5 态 */}
        <Section title="Button · 5 态" hint="hover 上浮 1px · pressed scale 0.96（spring.snappy）· loading 宽度不跳 · success ✓ 形变 · error ✕ + 2 次衰减抖动 + 触觉反馈">
          <Panel>
            <div className="flex flex-wrap gap-3">
              <Button state={btnState} onClick={runBtn}>发送消息</Button>
              <Button state={btnError} variant="ghost" onClick={triggerErr}>触发错误</Button>
              <Button variant="ghost" onClick={() => toast("点击成功", "success")}>成功 Toast</Button>
              <Button variant="ghost" onClick={() => toast("请求过快", "warn")}>警告 Toast</Button>
              <Button variant="ghost" disabled>禁用态</Button>
            </div>
          </Panel>
        </Section>

        {/* 2. Sheet */}
        <Section title="Sheet · 移动端可拖拽 / 桌面端 Dialog" hint="移动端拖面板下沿关闭（速度 > 500px/s 或位移 > 40% 判关，越界橡皮筋），桌面端 scale 0.94→1 + backdrop-blur">
          <Panel>
            <Button onClick={() => setSheet(true)}>打开工单诊断 Sheet</Button>
          </Panel>
        </Section>

        {/* 3. Toast */}
        <Section title="Toast · 顶部弹簧滑入 + 横向滑动删除 + 堆叠缩放" hint="堆叠时下方项缩小并后退（scale −0.08/层），左右滑动 > 80px 删除">
          <Panel>
            <Button variant="ghost" onClick={pushToasts}>连发 3 条 Toast</Button>
            <Button variant="ghost" onClick={() => toast("信息通知", "info")}>单条 info</Button>
            <Button variant="ghost" onClick={() => toast("保存成功", "success")}>单条 success</Button>
            <Button variant="ghost" onClick={() => toast("网络异常，重试", "error")}>单条 error</Button>
          </Panel>
        </Section>

        {/* 4. Segmented */}
        <Section title="Segmented · layoutId 滑块 + velocity stretch" hint="滑块用 layoutId 共享元素，按下瞬间轻微拉伸（velocity-based），切换带 spring.snappy">
          <Panel>
            <Segmented options={segOptions} value={seg} onChange={setSeg} />
            <p className="mt-3 text-xs text-[var(--text-2)]">当前选中：<code className="rounded bg-[var(--surface-2)] px-1.5 py-0.5">{seg}</code></p>
          </Panel>
        </Section>

        {/* 5. Ring + CountUp */}
        <Section title="Ring / CountUp · 环形进度 + count-up 数字" hint="环形 stroke-dashoffset 从 0 绘制到目标值（360ms easeOut），中心数字 count-up 600ms easeOutExpo，tabular-nums 防跳位">
          <Panel>
            <div className="flex flex-wrap items-center gap-6">
              <Ring pct={ringPct} showHintButton={ringPct < 0.6} onHintClick={() => toast("已转人工", "success")} />
              <div className="space-y-2">
                <div>
                  <span className="text-xs text-[var(--text-2)]">高置信 </span>
                  <CountUp value={93} suffix="%" className="font-semibold text-[var(--c-success)]" />
                </div>
                <div>
                  <span className="text-xs text-[var(--text-2)]">低置信 </span>
                  <CountUp value={45} suffix="%" className="font-semibold text-[var(--c-warn)]" />
                </div>
              </div>
            </div>
            <div className="mt-4 flex gap-2">
              <Button variant="ghost" onClick={() => setRingPct(0.93)}>0.93</Button>
              <Button variant="ghost" onClick={() => setRingPct(0.45)}>0.45</Button>
              <Button variant="ghost" onClick={() => setRingPct(0.21)}>0.21</Button>
            </div>
          </Panel>
        </Section>

        {/* 6. Skeleton */}
        <Section title="Skeleton · 骨架屏 shimmer" hint="长条 / 圆形 / 列表行 三型，shimmer 1.4s 循环；reduced-motion 降级为静态灰底">
          <Panel>
            <div className="flex flex-wrap gap-4">
              <div className="w-48"><Skeleton visible={skelVisible} variant="line" lines={3} /></div>
              <div className="w-48"><Skeleton visible={skelVisible} variant="list" lines={3} /></div>
              <div className="w-48"><Skeleton visible={skelVisible} variant="circle" /></div>
            </div>
            <div className="mt-4">
              <Button variant="ghost" onClick={() => setSkelVisible((v) => !v)}>{skelVisible ? "隐藏" : "显示"}骨架</Button>
            </div>
          </Panel>
        </Section>

        {/* 7. EmptyState */}
        <Section title="EmptyState · 空 / 错误 / 网络 / 鉴权 四态" hint="reduced-motion 降级为纯淡入，操作按钮延迟 220ms 入场">
          <Panel>
            <div className="flex flex-wrap gap-2">
              {(["empty", "error", "network", "auth"] as const).map((v) => (
                <Button key={v} variant="ghost" onClick={() => setEmptyVariant(v)}>{v}</Button>
              ))}
            </div>
            <div className="mt-4">
              <EmptyState
                variant={emptyVariant}
                title={emptyVariant === "empty" ? "暂无工单" : emptyVariant === "error" ? "加载失败" : emptyVariant === "network" ? "网络异常" : "鉴权失效"}
                description={
                  emptyVariant === "empty"
                    ? "当前筛选条件下没有匹配的工单"
                    : emptyVariant === "error"
                      ? "服务暂时不可用，请稍后重试"
                      : emptyVariant === "network"
                        ? "无法连接到后端，检查网络或切换 mock 通道"
                        : "请重新登录后再试"
                }
                action={
                  emptyVariant === "auth" ? (
                    <Button onClick={() => toast("跳转登录", "info")}>重新登录</Button>
                  ) : (
                    <Button variant="ghost" onClick={() => toast("重试中", "info")}>重试</Button>
                  )
                }
              />
            </div>
          </Panel>
        </Section>

        <footer className="mt-12 border-t border-[var(--border)] pt-4 text-xs text-[var(--text-2)]">
          所有组件均为受控可复用，状态由 props 驱动；reduced-motion 由 <code>tokens.isReducedMotion()</code> 在 JS 层 + <code>@media</code> 在 CSS 层双兜底。
        </footer>
      </div>

      {/* Sheet 内容 */}
      <Sheet open={sheet} onClose={() => setSheet(false)} title="工单诊断">
        <div className="flex items-center gap-6">
          <Ring pct={0.93} />
          <div className="space-y-1">
            <p className="text-xs text-[var(--text-2)]">置信度</p>
            <p className="text-2xl font-bold"><CountUp value={93} suffix="%" /></p>
            <p className="text-xs text-[var(--text-2)]">open 工单数：<CountUp value={3} /></p>
          </div>
        </div>
        <ul className="mt-5 space-y-2">
          {["policy/faq.md#refund", "kb/2026/order.md"].map((src, i) => (
            <motion.li
              key={src}
              initial={{ opacity: 0, x: 12 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: staggerDelay(i + 1), type: "spring", ...springs.snappy }}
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
          <Button className="w-full" onClick={() => { toast("已转人工", "success"); setSheet(false); }}>
            转人工工单
          </Button>
        </motion.div>
      </Sheet>
    </div>
  );
}
