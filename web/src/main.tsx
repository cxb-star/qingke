// 职责：应用入口 + 轻量 hash 路由 + 方向感视差转场 + 设置初始化 + 全局 Toast + 错误边界。
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { AnimatePresence } from "framer-motion";
import { DemoPage } from "./DemoPage";
import { StoryPage } from "./StoryPage";
import { ChatPage } from "./features/chat/ChatPage";
import { TicketsPage } from "./features/tickets/TicketsPage";
import { KnowledgePage } from "./features/knowledge/KnowledgePage";
import { RouteTransition } from "./features/layout/RouteTransition";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Toaster } from "./components/ui/Toast";
import { initSettings, useSettings } from "./features/settings/settingsStore";
import { ensureLiveToken, readDevSecret, writeDevSecret, normalizeSecret } from "./api/hmac";
import "./index.css";

type PageKey = "chat" | "tickets" | "story" | "demo" | "kb";

function resolve(hash: string): PageKey {
  if (hash === "#story") return "story";
  if (hash === "#tickets") return "tickets";
  if (hash === "#kb") return "kb";
  if (hash === "#demo") return "demo";
  return "chat";
}

const PAGES: Record<PageKey, () => React.JSX.Element> = {
  chat: () => <ChatPage />,
  tickets: () => <TicketsPage />,
  story: () => <StoryPage />,
  demo: () => <DemoPage />,
  kb: () => <KnowledgePage />,
};

const historyStack: string[] = [location.hash || "#chat"];
let lastPath: string = location.hash || "#chat";

initSettings();

// 启动时自动获取有效 HMAC token（live 模式）：
// 1. 确保 localStorage 有 dev secret，且剥掉误粘贴的 "AUTH_SECRET=" 前缀
// 2. 用 Web Crypto 按当前 secret 重签一次（本地计算，不发网络），保证 token 与密钥一致
async function initLiveToken(): Promise<void> {
  try {
    if (useSettings.getState().backendMode !== "live") return;
    const stored = readDevSecret();
    const secret = normalizeSecret(stored ?? "");
    if (!secret) {
      writeDevSecret("test-secret-for-local-dev");
    } else if (stored && secret !== stored) {
      writeDevSecret(secret); // 修正历史误存的 "AUTH_SECRET=xxx" 形态
    }
    const token = await ensureLiveToken();
    useSettings.getState().setTokenValid(!!token);
    if (token) console.log("[qingke] Live token initialized");
    else console.warn("[qingke] Live token missing AUTH_SECRET");
  } catch (e) {
    console.warn("[qingke] Failed to init live token:", e);
  }
}
void initLiveToken();

function App() {
  const [path, setPath] = useState(location.hash || "#chat");
  const [direction, setDirection] = useState<"forward" | "back">("forward");

  useEffect(() => {
    const onHash = () => {
      const next = location.hash || "#chat";
      const idx = historyStack.indexOf(next);
      const curIdx = historyStack.indexOf(lastPath);
      const isBack = idx !== -1 && idx < curIdx;
      setDirection(isBack ? "back" : "forward");
      setPath(next);
      if (idx !== -1) historyStack.length = idx + 1;
      else historyStack.push(next);
      lastPath = next;
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const key = resolve(path);

  return (
    <div className="relative h-[100dvh] overflow-hidden bg-[var(--bg)]">
      <AnimatePresence>
        <RouteTransition key={path} path={path} direction={direction}>
          {PAGES[key]()}
        </RouteTransition>
      </AnimatePresence>
      <Toaster />
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
);
