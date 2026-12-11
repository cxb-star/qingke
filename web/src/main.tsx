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
import { ensureLiveToken, readDevSecret, writeDevSecret } from "./api/hmac";
import { TOKEN_STORAGE_KEY } from "./api/adapters";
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
// 1. 确保 localStorage 有 dev secret
// 2. 用 Web Crypto 签发有效 token 存入 localStorage
async function initLiveToken(): Promise<void> {
  try {
    if (useSettings.getState().backendMode !== "live") return;
    if (!readDevSecret()) {
      writeDevSecret("test-secret-for-local-dev");
    }
    const existing = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (existing && existing.includes(".")) return;
    await ensureLiveToken();
    console.log("[qingke] Live token initialized");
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
