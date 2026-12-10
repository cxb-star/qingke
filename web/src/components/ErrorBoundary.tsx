// 职责：全局 React 错误边界。捕获渲染异常，展示 EmptyState（error 变体 + 重新加载按钮），
// 避免白屏。dev 环境打印错误堆栈。
import { Component, type ReactNode } from "react";
import { EmptyState } from "./ui/EmptyState";
import { Button } from "./ui/Button";

interface Props { children: ReactNode; }
interface State { hasError: boolean; error?: Error; }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(error: Error): State {
    if (process.env.NODE_ENV === "development") {
      console.error("[ErrorBoundary]", error);
    }
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    if (process.env.NODE_ENV === "development") {
      console.error("[ErrorBoundary] componentStack:", info.componentStack);
    }
  }

  render() {
    if (!this.state.hasError) return this.props.children;
    return (
      <div className="flex h-[100dvh] items-center justify-center bg-[var(--bg)] px-6">
        <EmptyState
          variant="error"
          title="页面出错了"
          description={this.state.error?.message || "渲染异常，请刷新重试"}
          action={<Button onClick={() => location.reload()}>重新加载</Button>}
        />
      </div>
    );
  }
}
