// 视图切换：不整页淡入。旧页直接让位，新页沿一条从左到右的 1px 发丝线揭开（clip-path），
// 与导航轨上的指示条滑动是同一次动作。视图本身是唯一滚动根。
import { forwardRef, useLayoutEffect, useRef } from "react";
import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { durations, easing, isReducedMotion } from "../../motion/tokens";

export interface RouteTransitionProps {
  path: string;
  direction?: "forward" | "back";
  title?: string;
  children: ReactNode;
}

export const RouteTransition = forwardRef<HTMLDivElement, RouteTransitionProps>(
  function RouteTransition({ path, direction = "forward", title, children }, ref) {
    const reduced = isReducedMotion();

    // 冷启动直接命中某个 hash 时，不要在首帧播放揭示动画
    const firstMount = useRef(true);
    useLayoutEffect(() => {
      firstMount.current = false;
    }, []);
    const isEntry = firstMount.current;

    const from = direction === "forward" ? "inset(0 0 0 100%)" : "inset(0 100% 0 0)";

    return (
      <motion.div
        ref={ref}
        initial={reduced || isEntry ? false : { clipPath: from }}
        animate={{ clipPath: "inset(0 0 0 0)" }}
        exit={{ opacity: 0, transition: { duration: reduced ? 0.01 : durations.micro / 1000 } }}
        transition={{ duration: reduced ? 0.01 : durations.macro / 1000, ease: easing }}
        style={{ position: "absolute", inset: 0 }}
        className="h-full overflow-hidden"
      >
        {title && <span className="sr-only">{title}</span>}
        {children}
      </motion.div>
    );
  },
);
