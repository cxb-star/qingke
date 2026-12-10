// 职责：Toast 系统。顶部弹簧滑入，堆叠时下方项缩小并后退。
// store 用 Zustand。
import { motion } from "framer-motion";
import { create } from "zustand";
import { springs, isReducedMotion } from "../../motion/tokens";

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
    set((s) => ({ toasts: [...s.toasts, { id: nextId++, text, variant }].slice(-4) })),
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));

const ACCENT: Record<ToastVariant, string> = {
  info: "var(--c-primary)",
  success: "var(--c-success)",
  warn: "var(--c-warn)",
  error: "var(--c-danger)",
};

export function Toaster() {
  const toasts = useToastStore((s) => s.toasts);
  const dismiss = useToastStore((s) => s.dismiss);
  const reduced = isReducedMotion();
  if (typeof document === "undefined") return null;
  return (
    <div className="pointer-events-none fixed right-4 top-4 z-[999] flex flex-col gap-2">
      {toasts.map((t, i) => (
        <motion.div
          key={t.id}
          initial={{ opacity: 0, x: reduced ? 0 : -16 }}
          animate={{ opacity: 1, x: 0, scale: 1 - i * 0.08, transition: { type: "spring", ...springs.snappy } }}
          style={{ zIndex: 100 - i, filter: `brightness(${1 - i * 0.05})` }}
          className="pointer-events-auto flex w-72 items-center gap-3 rounded-xl bg-[var(--surface)] px-4 py-3
            shadow-[var(--shadow-2)] ring-1 ring-[var(--border)] cursor-grab active:cursor-grabbing select-none"
        >
          <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: ACCENT[t.variant] }} />
          <span className="text-sm text-[var(--text)]">{t.text}</span>
          <button
            type="button"
            className="ml-auto text-xs text-[var(--text-2)] hover:text-[var(--text)]"
            onClick={() => dismiss(t.id)}
            aria-label="关闭通知"
          >
            ✕
          </button>
        </motion.div>
      ))}
    </div>
  );
}

export function toast(text: string, variant: ToastVariant = "info") {
  useToastStore.getState().push(text, variant);
}
