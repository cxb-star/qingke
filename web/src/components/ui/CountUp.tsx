// 职责：数字 count-up（easeOutExpo，600ms，tabular-nums 防跳位）。受控：外部传 value，内部 rAF 从 0 滚到 value。
import { useEffect, useRef, useState } from "react";

export interface CountUpProps {
  value: number;
  /** 入场上移 8px（reduced-motion 时关闭） */
  durationMs?: number;
  /** 是否从 0 开始滚动；false 则直接显示 value（用于"重播"场景） */
  fromZero?: boolean;
  suffix?: string;
  className?: string;
}

export function CountUp({ value, durationMs = 600, fromZero = true, suffix = "", className = "" }: CountUpProps) {
  const ref = useRef<HTMLSpanElement>(null);
  const [display, setDisplay] = useState(fromZero ? 0 : value);
  const started = useRef(false);

  useEffect(() => {
    if (!fromZero || started.current) return;
    started.current = true;
    const el = ref.current;
    if (!el) return;
    // IntersectionObserver：元素进入视口才启动 rAF
    const io = new IntersectionObserver(
      ([entry]) => {
        if (!entry?.isIntersecting) return;
        io.disconnect();
        let raf = 0;
        const start = performance.now();
        const tick = (now: number) => {
          const p = Math.min(1, (now - start) / durationMs);
          const eased = 1 - Math.pow(2, -10 * p); // easeOutExpo
          setDisplay(Math.round(value * eased * 100) / 100);
          if (p < 1) raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
        return () => cancelAnimationFrame(raf);
      },
      { threshold: 0.4 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [value, durationMs, fromZero]);

  // 外部 value 变化（非入场）时直接同步，避免 count-up 二次滚动
  useEffect(() => {
    if (started.current) setDisplay(value);
  }, [value]);

  return (
    <span
      ref={ref}
      className={className}
      style={{ fontVariantNumeric: "tabular-nums", display: "inline-block", minWidth: String(value).length + suffix.length } as React.CSSProperties}
    >
      {display}
      {suffix}
    </span>
  );
}
