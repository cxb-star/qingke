// 职责：SSE 解析器单测。验证粘包 / 半包 / done 帧 / 取消 / 断流 五条契约路径 + normalizeSseEvent。
import { describe, it, expect, vi } from "vitest";
import { openSseStream } from "./sse";
import { normalizeSseEvent } from "./adapters";

function fakeStream(frames: string[]): Body {
  const encoder = new TextEncoder();
  const chunks = frames.map((f) => encoder.encode(f));
  return new ReadableStream({
    start(controller) {
      chunks.forEach((c) => controller.enqueue(c));
      controller.close();
    },
  }) as unknown as Body;
}

function fakeFetch(frames: string[], status = 200): typeof fetch {
  return vi.fn().mockResolvedValue({
    ok: status < 400,
    status,
    body: fakeStream(frames),
  }) as unknown as typeof fetch;
}

describe("openSseStream", () => {
  it("正常分片：逐帧交付 + done 帧带元数据", async () => {
    const onData = vi.fn();
    const onDone = vi.fn();
    const frames = [
      'data: {"chunk":"你","done":false}\n\n',
      'data: {"chunk":"好","done":false}\n\n',
      'data: {"chunk":"","done":true,"confidence":0.93,"sources":["a.md"]}\n\n',
    ];
    await openSseStream("/chat/sse", { q: 1 }, {}, new AbortController().signal, {
      onData, onDone,
    }, fakeFetch(frames));
    expect(onData).toHaveBeenCalledTimes(2);
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ confidence: 0.93, done: true }));
  });

  it("粘包：一个 chunk 含两条 event，逐条交付", async () => {
    const onData = vi.fn();
    const onDone = vi.fn();
    const frames = [
      'data: {"chunk":"A","done":false}\n\ndata: {"chunk":"B","done":false}\n\n',
      'data: {"chunk":"","done":true}\n\n',
    ];
    await openSseStream("/chat/sse", { q: 1 }, {}, new AbortController().signal, { onData, onDone }, fakeFetch(frames));
    expect(onData).toHaveBeenCalledTimes(2);
  });

  it("半包：分片被切断，buffer 拼接后还原", async () => {
    const onDone = vi.fn();
    const frames = [
      'data: {"chunk":"","',
      'done":true,"confidence":0.9}\n\n',
    ];
    await openSseStream("/chat/sse", { q: 1 }, {}, new AbortController().signal, { onData: vi.fn(), onDone }, fakeFetch(frames));
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ confidence: 0.9, done: true }));
  });

  it("预取消：调用方已 abort 时直接 onAborted(\"aborted\")，不发请求", async () => {
    const ac = new AbortController();
    ac.abort();
    const onAborted = vi.fn();
    const f = fakeFetch([]);
    await openSseStream("/chat/sse", { q: 1 }, {}, ac.signal, { onData: vi.fn(), onAborted }, f);
    expect(onAborted).toHaveBeenCalledWith("aborted");
  });

  it("断流：正常读完但无 done 帧 → onAborted(\"network\")", async () => {
    const onAborted = vi.fn();
    const frames = ['data: {"chunk":"x","done":false}\n\n'];
    await openSseStream("/chat/sse", { q: 1 }, {}, new AbortController().signal, { onData: vi.fn(), onAborted }, fakeFetch(frames));
    expect(onAborted).toHaveBeenCalledWith("network");
  });

  it("非 2xx：onAborted(\"network\")", async () => {
    const onAborted = vi.fn();
    await openSseStream("/chat/sse", { q: 1 }, {}, new AbortController().signal, { onData: vi.fn(), onAborted }, fakeFetch([], 500));
    expect(onAborted).toHaveBeenCalledWith("network");
  });
});

describe("normalizeSseEvent", () => {
  it("结构化错误帧保留 error + retry_after_ms", () => {
    const e = normalizeSseEvent({ error: "rate_limited", retry_after_ms: 1500, done: true });
    expect(e.error).toBe("rate_limited");
    expect(e.retry_after_ms).toBe(1500);
  });

  it("字符串帧解析", () => {
    const e = normalizeSseEvent('{"error":"unauthorized","done":true}');
    expect(e.error).toBe("unauthorized");
  });

  it("非法 JSON 不抛错", () => {
    expect(() => normalizeSseEvent("not json")).not.toThrow();
  });
});
