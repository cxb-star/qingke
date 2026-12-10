// 职责：设置全局状态（Zustand）。主题 / 通道 / mock 剧本 / 减少动态效果 / token 状态 / 后端模式。
// 持久化：theme、channel、reducedMotion、backendMode 写 localStorage（刷新保留）；scenario、tokenValid 会话级。
// 主题写 document.documentElement.dataset.theme；通道影响 client.ts 的 channelPrefix；
// backendMode 影响 useSseChat 的 useMock（live = 走真实 fetch，mock = 纯前端演示）。
import { create } from "zustand";
import { TOKEN_STORAGE_KEY } from "../../api/adapters";
import { setReducedMotionOverride } from "../../motion/tokens";

export type Theme = "light" | "dark";
export type Channel = "direct" | "mcp";
export type MockScenario = "normal" | "low_conf" | "need_human" | "auth_fail" | "rate_limit" | "slow" | "cut_off";
/** mock = 纯前端演示；live = 打真实后端（vite proxy → 8000） */
export type BackendMode = "mock" | "live";

interface SettingsState {
  theme: Theme;
  channel: Channel;
  scenario: MockScenario;
  reducedMotion: boolean;
  tokenValid: boolean;
  backendMode: BackendMode;
  setTheme: (t: Theme) => void;
  setChannel: (c: Channel) => void;
  setScenario: (s: MockScenario) => void;
  setReducedMotion: (v: boolean) => void;
  setTokenValid: (v: boolean) => void;
  setBackendMode: (m: BackendMode) => void;
}

const LS = {
  theme: "qingke.theme",
  channel: "qingke.channel",
  reduced: "qingke.reduced_motion",
  backend: "qingke.backend_mode",
};

function readLS<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v !== null ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}

function writeLS(key: string, v: unknown) {
  try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* 隐私模式忽略 */ }
}

function applyTheme(t: Theme) {
  if (typeof document === "undefined") return;
  document.documentElement.setAttribute("data-theme", t);
}

export const useSettings = create<SettingsState>((set) => ({
  theme: readLS<Theme>(LS.theme, "dark"),
  channel: readLS<Channel>(LS.channel, "direct"),
  scenario: "normal",
  reducedMotion: readLS<boolean>(LS.reduced, false),
  tokenValid: true,
  backendMode: readLS<BackendMode>(LS.backend, "mock"),
  setTheme: (t) => { applyTheme(t); writeLS(LS.theme, t); set({ theme: t }); },
  setChannel: (c) => { writeLS(LS.channel, c); set({ channel: c }); },
  setScenario: (s) => set({ scenario: s }),
  setReducedMotion: (v) => { writeLS(LS.reduced, v); setReducedMotionOverride(v); set({ reducedMotion: v }); },
  setTokenValid: (v) => set({ tokenValid: v }),
  setBackendMode: (m) => { writeLS(LS.backend, m); set({ backendMode: m }); },
}));

export function initSettings() {
  const s = useSettings.getState();
  applyTheme(s.theme);
  setReducedMotionOverride(s.reducedMotion);
  let tokenValid = true;
  try {
    const stored = localStorage.getItem(TOKEN_STORAGE_KEY);
    tokenValid = !!stored || true;
  } catch { /* 隐私模式 */ }
  s.setTokenValid(tokenValid);
}
