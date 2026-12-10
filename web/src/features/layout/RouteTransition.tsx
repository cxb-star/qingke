// 职责：路由方向感视差。前进 → 右滑入 / 左滑出；返回 → 反向。
// 30% 视差用固定 px；reduced-motion 降级为纯淡入。
// absolute inset-0 叠放（与 AnimatePresence 兄弟页同占 100dvh 盒），整页 overflow-y-auto 做唯一滚动根。
// 冷启动直接 goto #tickets 时，AnimatePresence 检测到"非首子"会卡在中间帧 → 用 useLayoutEffect 在 commit 前
// 把入场动画"跳过"（直接 set 到目标），避免 opacity 冻结在 0.02。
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
    const from = reduced ? 0 : direction === "forward" ? 112 : -112;
    const to = reduced ? 0 : direction === "forward" ? -112 : 112;

    // 标记"这是首帧挂载"——首帧直接定位到目标，不播放位移入场（退场仍走 exit）
    const firstMount = useRef(true);
    useLayoutEffect(() => {
      firstMount.current = false;
    }, []);

    const isEntry = firstMount.current;
    // 首帧挂载（冷启动）：initial 直接 = 目标，无入场位移；否则播放视差入场
    const initial = isEntry
      ? { opacity: 1, x: 0 }
      : reduced
        ? { opacity: 0, x: 0 }
        : { opacity: 0, x: from };

    return (
      <motion.div
        ref={ref}
        initial={initial}
        animate={{ opacity: 1, x: 0 }}
        exit={
          reduced
            ? { opacity: 0, transition: { duration: durations.micro } }
            : { opacity: 0, x: to, transition: { duration: durations.macro, ease: easing } }
        }
        transition={{ duration: durations.macro, ease: easing }}
        style={{ position: "absolute", inset: 0, willChange: "transform, opacity" }}
        className="h-full overflow-y-auto"
      >
        {title && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: durations.base / 1000, duration: durations.base }}
            className="sr-only"
          >
            {title}
          </motion.div>
        )}
        {children}
      </motion.div>
    );
  },
);
