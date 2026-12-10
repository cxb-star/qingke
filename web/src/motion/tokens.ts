// 职责：动效 token 唯一事实源。spring ×3、时长 ×3、缓动 ×1、stagger、reduced-motion 降级。
// 禁止组件里写魔法数字。isReducedMotion 同时参考系统偏好 + 用户在设置里的手动覆盖。
export const springs = {
  snappy: { stiffness: 420, damping: 32, mass: 1 },
  sheet: { stiffness: 300, damping: 30, mass: 1 },
  soft: { stiffness: 180, damping: 22, mass: 1 },
} as const;

export const durations = { micro: 120, base: 220, macro: 360 } as const;
export const easing = [0.2, 0.8, 0.2, 1] as [number, number, number, number];

export const staggerStep = 50;
export const staggerMax = 500;

export function staggerDelay(index: number): number {
  return Math.min(index * staggerStep, staggerMax);
}

/** 用户手动覆盖（设置 Sheet 里的"减少动态效果"开关），由 settingsStore 写入，避免循环依赖用模块级变量。 */
let userReducedOverride = false;
export function setReducedMotionOverride(v: boolean) { userReducedOverride = v; }
export function getReducedMotionOverride() { return userReducedOverride; }

export function isReducedMotion(): boolean {
  if (userReducedOverride) return true;
  return typeof matchMedia !== "undefined" &&
    matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function fadeSlideUp() {
  return {
    initial: { opacity: 0, ...(isReducedMotion() ? {} : { y: 8 }) },
    animate: { opacity: 1, y: 0 },
    exit: { opacity: 0, ...(isReducedMotion() ? {} : { y: 4 }) },
    transition: { duration: durations.micro, ease: easing },
  } as const;
}

export type SpringName = keyof typeof springs;
