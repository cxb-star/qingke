// 职责：弹出面板。移动端底部 Sheet（可拖拽关闭、遮罩随手指联动）/ 桌面端居中 Dialog（scale 0.94→1）。
// 内容层用普通 div（不用 motion 嵌套），避免 motion 的 style={{y}} 与子元素入场动画冲突。
// 手势：越界橡皮筋、松手按速度/位移判断关闭或回弹、关闭动量延续。
// 无障碍：焦点陷阱、Esc 关闭、关闭后焦点回触发元素、aria-modal。
import { AnimatePresence, motion, useDragControls, useMotionValue, useTransform } from "framer-motion";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { springs, durations, easing, isReducedMotion } from "../../motion/tokens";

export interface SheetProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  dragDismissThresholdPct?: number;
}

const VELOCITY_DISMISS = 500;
const PANEL_H = 420;

function isMobile() {
  return typeof window !== "undefined" && window.matchMedia("(max-width: 768px)").matches;
}

export function Sheet({ open, onClose, title, children, dragDismissThresholdPct = 0.4 }: SheetProps) {
  const [mobile] = useState(isMobile);
  const reduced = isReducedMotion();
  const panelRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLElement | null>(null);
  const dragControls = useDragControls();

  const y = useMotionValue(0);
  const overlayOpacity = useTransform(y, [0, PANEL_H], [0.4, 0]);
  const overlayBlur = useTransform(y, [0, PANEL_H], [12, 0]);

  useEffect(() => {
    if (!open) return;
    triggerRef.current = document.activeElement as HTMLElement | null;
    const panel = panelRef.current;
    const focusables = () =>
      Array.from(
        panel?.querySelectorAll<HTMLElement>(
          "button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])",
        ) ?? [],
      ).filter((el) => el.offsetParent !== null);
    panel?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Tab") {
        const els = focusables();
        if (els.length === 0) return;
        const first = els[0], last = els[els.length - 1];
        const active = document.activeElement;
        if (e.shiftKey && active === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && active === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      triggerRef.current?.focus();
    };
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50">
          <motion.div
            className="absolute inset-0 bg-black"
            style={{ opacity: overlayOpacity, backdropFilter: reduced ? undefined : `blur(${overlayBlur.get()}px)` }}
            onClick={onClose}
          />

          <motion.div
            ref={panelRef}
            role="dialog"
            aria-modal="true"
            aria-label={title}
            tabIndex={-1}
            className={`absolute ${
              mobile
                ? "inset-x-0 bottom-0 rounded-t-[12px]"
                : "inset-0 m-auto w-[600px] max-w-[92vw] rounded-[12px]"
            } border border-[var(--seam)] bg-[var(--panel)] shadow-[var(--shadow-2)]
              max-h-[76vh] overflow-y-auto p-5 focus:outline-none`}
            style={{ y }}
            drag={mobile ? "y" : false}
            dragListener={false}
            dragControls={dragControls}
            dragConstraints={{ top: 0, bottom: 0, left: 0, right: 0 }}
            dragElastic={{ top: 0, bottom: 0.08, left: 0, right: 0 }}
            onDrag={(_, info) => { y.set(info.offset.y); }}
            onDragEnd={(_, info) => {
              const dragDistance = Math.abs(info.offset.y);
              const velocity = Math.abs(info.velocity.y);
              if (velocity > VELOCITY_DISMISS || dragDistance > PANEL_H * dragDismissThresholdPct) {
                onClose();
              }
            }}
            initial={reduced ? { opacity: 0 } : mobile ? { y: PANEL_H } : { scale: 0.94, opacity: 0 }}
            animate={
              reduced
                ? { opacity: 1, y: 0, transition: { duration: durations.micro } }
                : mobile
                  ? { y: 0, transition: { type: "spring", ...springs.sheet } }
                  : { scale: 1, opacity: 1, transition: { type: "spring", ...springs.sheet } }
            }
            exit={
              reduced
                ? { opacity: 0, transition: { duration: durations.micro } }
                : mobile
                  ? { y: PANEL_H, transition: { type: "spring", ...springs.sheet } }
                  : { scale: 0.94, opacity: 0, transition: { duration: durations.micro, ease: easing } }
            }
          >
            {/* 标题层：普通 div，不用 motion（避免与 style={{y}} 层嵌套） */}
            <div className="mb-4 flex items-center justify-between">
              <div
                onPointerDown={(e) => mobile && dragControls.start(e)}
                className="flex-1 cursor-grab"
                style={{ touchAction: "none" }}
              >
                <h2 className="text-[14px] font-semibold tracking-[0.01em] text-[var(--ink)]">{title}</h2>
              </div>
              <motion.button
                type="button"
                onClick={onClose}
                className="flex h-7 w-7 items-center justify-center rounded-[6px] text-[var(--ink-3)] transition-colors hover:bg-[var(--raised)] hover:text-[var(--ink-2)]"
                whileTap={{ scale: 0.94 }}
                aria-label="关闭"
              >
                <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
                  <path d="M4 4l8 8M12 4l-8 8" />
                </svg>
              </motion.button>
            </div>
            {/* 内容层：普通 div，子组件自管入场动画 */}
            <div>{children}</div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}
