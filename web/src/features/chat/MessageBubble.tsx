// 消息：坐席（用户）右侧是一条窄边标记的块；助手（AI）左侧是一块面板，回答正文靠左对齐的可读列，
// 收尾附一张「证据条」——来源、置信度、兜底入口在同一个水平带上，让出处和答案同等显眼。
import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { isReducedMotion, durations, easing } from "../../motion/tokens";
import type { ChatMessage } from "./chatStore";
import { HumanCard } from "./HumanCard";
import { IconChevronRight, IconLayers, IconClose } from "../../components/icons";

export interface MessageBubbleProps {
  msg: ChatMessage;
  onRetry: (id: string) => void;
  onOpenTicket?: (no: string) => void;
}

/** 挂载后下一帧再显示，保证入场动画一定播放（避免 StrictMode 重渲染吞掉初始帧）。 */
function useArmed() {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => setArmed(true));
    return () => cancelAnimationFrame(id);
  }, []);
  return armed;
}

function Thinking() {
  return (
    <span className="inline-flex items-center gap-1 py-1" aria-label="正在思考">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="block h-1 w-1 rounded-full bg-[var(--ink-3)]"
          animate={{ opacity: [0.25, 1, 0.25] }}
          transition={{ duration: 1.1, repeat: Infinity, delay: i * 0.18 }}
        />
      ))}
    </span>
  );
}

function Caret() {
  return (
    <motion.span
      className="ml-0.5 inline-block h-[1.05em] w-[2px] translate-y-[0.15em] bg-[var(--accent)]"
      animate={{ opacity: [1, 0.15] }}
      transition={{ duration: 0.85, repeat: Infinity, repeatType: "reverse" }}
      aria-hidden
    />
  );
}

/** 置信度：一条横向刻度而不是圆环——更像仪表，也更容易和文字并排。 */
function ConfidenceGauge({ value }: { value: number }) {
  const pct = Math.max(0, Math.min(1, value));
  const level = pct >= 0.7 ? "live" : pct >= 0.4 ? "hold" : "stop";
  const color = `var(--${level})`;
  return (
    <span className="inline-flex items-center gap-1.5" title={`置信度 ${Math.round(pct * 100)}%`}>
      <span className="eyebrow">CONF</span>
      <span className="relative block h-[3px] w-14 overflow-hidden rounded-full bg-[var(--seam)]">
        {pct > 0 ? (
          <motion.span
            className="absolute inset-y-0 left-0 rounded-full"
            style={{ background: color, minWidth: 2 }}
            initial={{ width: 0 }}
            animate={{ width: `${pct * 100}%` }}
            transition={{ duration: durations.macro / 1000, ease: easing }}
          />
        ) : (
          <span className="absolute inset-y-0 left-0 w-0.5 rounded-full" style={{ background: color }} aria-hidden />
        )}
      </span>
      <span className="mono text-[11px] font-medium" style={{ color }}>{Math.round(pct * 100)}</span>
    </span>
  );
}

function EvidenceBar({ meta, onOpenTicket }: { meta: NonNullable<ChatMessage["meta"]>; onOpenTicket?: (no: string) => void }) {
  const armed = useArmed();
  const sources = meta.sources ?? [];
  const hasConf = meta.confidence !== undefined;
  if (!sources.length && !hasConf && !meta.need_human) return null;

  return (
    <div
      className="mt-3 border-t border-[var(--seam)] pt-2.5"
      style={{
        opacity: armed ? 1 : 0,
        transition: `opacity ${durations.base}ms ${easing}`,
      }}
    >
      {sources.length > 0 && (
        <div className="mb-2 flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="eyebrow inline-flex items-center gap-1">
            <IconLayers size={11} />
            来源
          </span>
          {sources.map((src, i) => (
            <motion.span
              key={`${src}-${i}`}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.06 * i, duration: durations.micro / 1000 }}
              className="mono rounded-[3px] bg-[var(--raised)] px-1.5 py-0.5 text-[11px] text-[var(--ink-2)]"
            >
              {src}
            </motion.span>
          ))}
        </div>
      )}

      {hasConf && (
        <div className="flex flex-wrap items-center gap-3">
          <ConfidenceGauge value={meta.confidence!} />
          {meta.confidence! < 0.6 && !meta.need_human && (
            <span className="text-[11px] text-[var(--ink-3)]">置信度偏低，建议转人工</span>
          )}
        </div>
      )}
      {meta.need_human && (
        <div className="mt-2">
          <HumanCard ticketNo={meta.ticket_no ?? ""} onOpenTicket={onOpenTicket} />
        </div>
      )}
    </div>
  );
}

export function MessageBubble({ msg, onRetry, onOpenTicket }: MessageBubbleProps) {
  const isUser = msg.role === "user";
  const meta = msg.meta;
  const streaming = meta?.streaming ?? false;
  const interrupted = meta?.interrupted ?? false;
  const failed = meta?.failed ?? false;
  const hasText = msg.text.length > 0;
  const reduced = isReducedMotion();
  const configError = meta?.configError;

  if (isUser) {
    return (
      <motion.div
        layout
        initial={reduced ? { opacity: 0 } : { opacity: 0, x: 10 }}
        animate={{ opacity: 1, x: 0 }}
        exit={{ opacity: 0 }}
        transition={{ duration: durations.base / 1000, ease: easing }}
        className="flex justify-end pl-10"
      >
        <div className="relative max-w-[72ch] rounded-[10px] border border-[var(--seam)] bg-[var(--raised)] py-2.5 pl-3 pr-3.5">
          <span className="absolute left-0 top-2 bottom-2 w-[2px] rounded-full bg-[var(--seam-strong)]" aria-hidden />
          <p className="whitespace-pre-wrap text-[14px] leading-[1.65] text-[var(--ink)]">{msg.text}</p>
        </div>
      </motion.div>
    );
  }

  return (
    <motion.div
      layout
      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: durations.base / 1000, ease: easing }}
      className="pr-6"
    >
      <div className="mb-1.5 flex items-center gap-1.5">
        <span className="block h-1 w-1 rounded-[1px] bg-[var(--accent)]" aria-hidden />
        <span className="eyebrow">AGENT</span>
      </div>
      <div className="max-w-[76ch] border-l border-[var(--seam)] pl-3.5">
        {!hasText && streaming && <Thinking />}
        {!hasText && !streaming && !configError && (meta?.need_human || meta?.confidence !== undefined) && (
          <p className="text-[13px] text-[var(--ink-2)]">未能直接给出答案，已准备人工接手。</p>
        )}

        {configError && (
          <div
            className="rounded-[8px] border px-3 py-2.5"
            style={{ borderColor: "color-mix(in srgb, var(--stop) 45%, transparent)", background: "color-mix(in srgb, var(--stop) 8%, transparent)" }}
            role="alert"
          >
            <p className="flex items-center gap-1.5 text-[12.5px] font-medium" style={{ color: "var(--stop)" }}>
              <IconClose size={12} /> 无法输出：缺少必要配置
            </p>
            <p className="mt-1 text-[12px] leading-relaxed text-[var(--ink-2)]">{configError.message}</p>
            {configError.missing && configError.missing.length > 0 && (
              <ul className="mt-2 space-y-1">
                {configError.missing.map((m) => (
                  <li key={m.key} className="text-[11.5px] text-[var(--ink-2)]">
                    <span className="mono text-[var(--ink)]">{m.label}</span>
                    <span className="ml-1 text-[var(--ink-3)]">缺 {m.missing_env.join(" / ")}</span>
                    <div className="text-[11px] text-[var(--ink-3)]">{m.hint}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {hasText && (
          <p className="whitespace-pre-wrap text-[14.5px] leading-[1.75] text-[var(--ink)]">
            {msg.text}
            {streaming && <Caret />}
          </p>
        )}

        {!streaming && meta && hasText && <EvidenceBar meta={meta} onOpenTicket={onOpenTicket} />}

        {(interrupted || (failed && !configError)) && (
          <div className="mt-2.5 flex items-center gap-2 border-t border-[var(--seam)] pt-2">
            <span className="text-[11px]" style={{ color: "var(--stop)" }}>{interrupted ? "已中断" : "回答失败"}</span>
            <button
              type="button"
              onClick={() => onRetry(msg.id)}
              className="inline-flex items-center gap-0.5 text-[11px] text-[var(--ink-2)] underline decoration-[var(--seam-strong)] underline-offset-2 hover:text-[var(--ink)]"
            >
              重新发送 <IconChevronRight size={11} />
            </button>
          </div>
        )}
      </div>
    </motion.div>
  );
}
