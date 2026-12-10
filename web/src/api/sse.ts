// 职责：手写 SSE 解析（fetch + ReadableStream，可注入 Authorization 头）。处理粘包/半包/取消/断流。
// 契约要求：不能用 EventSource（无法带自定义头）。收尾帧 {"done": true}。
export interface SseCallbacks {
  onData: (data: string) => void;
  onDone?: (meta?: Record<string, unknown>) => void;
  onAborted?: (reason: "aborted" | "network") => void;
}

/**
 * 从 POST body 发起 SSE 流。返回 cleanup 函数（幂等）。
 * - 半包：Readline 切到下一个 \n\n 才交付一条完整 event
 * - 粘包：同一次 chunk 可能含多条，逐条吐出
 * - 取消：AbortController.abort() → onAborted("aborted")
 * - 网络中断：fetch 流中途断 → onAborted("network")
 */
export async function openSseStream(
  url: string,
  body: unknown,
  headers: Record<string, string>,
  signal: AbortSignal,
  cb: SseCallbacks,
  fetchImpl: typeof fetch = fetch,
): Promise<void> {
  const ac = new AbortController();
  const onOuterAbort = () => ac.abort();
  signal.addEventListener("abort", onOuterAbort);
  // 外部 signal 已 abort（调用方在上游取消）：直接落回，不发请求
  if (signal.aborted) { cb.onAborted?.("aborted"); return; }

  let buffer = "";
  let settled = false;
  const settle = (reason: "aborted" | "network") => {
    if (settled) return;
    settled = true;
    signal.removeEventListener("abort", onOuterAbort);
    cb.onAborted?.(reason);
  };

  try {
    const res = await fetchImpl(url, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", ...headers },
      signal: ac.signal,
    });
    if (!res.ok || !res.body) {
      // 非 2xx：按网络层失败处理，4xx/5xx 的语义交给 client.ts 的统一映射
      settle("network");
      return;
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");

    const drain = async (): Promise<void> => {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let idx: number;
        // 契约的帧分隔是 \n\n（data: <json>\n\n）
        while ((idx = buffer.indexOf("\n\n")) !== -1) {
          const frame = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);
          const line = frame.startsWith("data:") ? frame.slice(5).trim() : frame.trim();
          if (!line) continue;
          if (settled) return;
          // 收尾帧：JSON 解析失败不中断，仍走 onDone 让上层走失败兜底
          let meta: Record<string, unknown> | undefined;
          try {
            const parsed = JSON.parse(line);
            if (parsed && typeof parsed === "object" && parsed.done === true) {
              meta = parsed;
            }
          } catch { /* 非 JSON 帧忽略 */ }
          if (meta !== undefined) { cb.onDone?.(meta); return; }
          cb.onData(line);
        }
      }
      // 正常读完但没收到 done 帧：按中断处理（半条回答）
      if (!settled) settle("network");
    };

    await drain();
  } catch (err) {
    if ((err as Error).name === "AbortError") settle("aborted");
    else settle("network");
  } finally {
    signal.removeEventListener("abort", onOuterAbort);
  }
}
