// 通知：右下方一条方角条，左侧 2px 语义色条，堆叠时后面的退后变暗。
import { motion, AnimatePresence } from "framer-motion";
import { create } from "zustand";
import { isReducedMotion, durations, easing } from "../../motion/tokens";
import { IconClose } from "../icons";

export type ToastVariant = "info" | "success" | "warn" | "error";

export interface ToastItem { id: number; text: string; variant: ToastVariant; }

interface ToastStore {
  toasts: ToastItem[];
  push: (text: string, variant?: ToastVariant) => void;
  dismiss: (id: number) => void;
}

let nextId = 1;
export const useToastStore = create<ToastStore>((set) => ({
  toasts: [],
  push: (text, variant = "info") =>
    set((s) => ({ toasts: [...s.toasts, { id: nextId++, text, variant }].slice(-3) })),
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));

const ACCENT: Record<ToastVariant, string> = {
  info: "var(--accent)",
  success: "var(--live)",
  warn: "var(--hold)",
  error: "var(--stop)",
};

export function Toaster() {
  const toasts = useToastStore((s) => s.toasts);
  const dismiss = useToastStore((s) => s.dismiss);
  const reduced = isReducedMotion();
  return (
    <div className="pointer-events-none fixed bottom-20 right-3 z-[999] flex flex-col items-end gap-1.5 md:bottom-4 md:right-4">
      <AnimatePresence initial={false}>
        {toasts.map((t) => (
          <motion.div
            key={t.id}
            initial={reduced ? { opacity: 0 } : { opacity: 0, x: 12 }}
            animate={{ opacity: 1, x: 0 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, x: 12 }}
            transition={{ duration: durations.base / 1000, ease: easing }}
            className="pointer-events-auto flex max-w-[340px] items-center gap-2.5 rounded-[7px] border border-[var(--seam)] bg-[var(--panel)] py-2 pl-2.5 pr-2 shadow-[var(--shadow-2)]"
            role="status"
          >
            <span className="h-4 w-[2px] shrink-0 rounded-full" style={{ background: ACCENT[t.variant] }} aria-hidden />
            <span className="text-[12px] leading-snug text-[var(--ink)]">{t.text}</span>
            <button
              type="button"
              className="ml-1 shrink-0 text-[var(--ink-3)] hover:text-[var(--ink-2)]"
              onClick={() => dismiss(t.id)}
              aria-label="关闭通知"
            >
              <IconClose size={11} />
            </button>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

export function toast(text: string, variant: ToastVariant = "info") {
  useToastStore.getState().push(text, variant);
}
