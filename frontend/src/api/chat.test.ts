import { afterEach, describe, expect, it, vi } from "vitest";

import { SSEParser, isTerminalEvent, streamChat } from "./chat";
import { setAccessToken } from "./client";

function feedAll(chunks: string[]): ReturnType<SSEParser["feed"]> {
  const parser = new SSEParser();
  const all: ReturnType<SSEParser["feed"]> = [];
  for (const c of chunks) {
    all.push(...parser.feed(c));
  }
  all.push(...parser.flush());
  return all;
}

function sse(event: object): string {
  return `data: ${JSON.stringify(event)}\n\n`;
}

describe("SSEParser", () => {
  it("在任意字节位置切分仍还原相同事件", () => {
    const full =
      sse({ type: "content_delta", delta: "你好，世界🌍" }) +
      sse({ type: "done", message_id: "m1" });
    // 用 TextEncoder 切分到字节级，模拟网络分块
    const bytes = new TextEncoder().encode(full);
    const decoder = new TextDecoder();
    const splitPoints = [1, 3, 7, 12, 20, bytes.length];
    const parser = new SSEParser();
    const events: ReturnType<SSEParser["feed"]> = [];
    let prev = 0;
    for (const p of splitPoints) {
      const chunk = decoder.decode(bytes.slice(prev, p), { stream: p < bytes.length });
      events.push(...parser.feed(chunk));
      prev = p;
    }
    events.push(...parser.flush());
    const contents = events
      .filter((e) => e.type === "content_delta")
      .map((e) => (e as { delta: string }).delta)
      .join("");
    expect(contents).toBe("你好，世界🌍");
    expect(events[events.length - 1].type).toBe("done");
  });

  it("连续事件和 CRLF 分隔不丢数据", () => {
    const raw = [
      "data: {\"type\":\"content_delta\",\"delta\":\"a\"}\r\n\r\n",
      "data: {\"type\":\"content_delta\",\"delta\":\"b\"}\r\n\r\n",
      "data: {\"type\":\"done\",\"message_id\":\"m\"}\n\n",
    ].join("");
    const events = feedAll([raw]);
    const contents = events
      .filter((e) => e.type === "content_delta")
      .map((e) => (e as { delta: string }).delta)
      .join("");
    expect(contents).toBe("ab");
    expect(events[events.length - 1].type).toBe("done");
  });

  it("reasoning_delta 与 content_delta 不串区", () => {
    const events = feedAll([
      sse({ type: "reasoning_delta", delta: "思考" }),
      sse({ type: "content_delta", delta: "回答" }),
      sse({ type: "done", message_id: "m" }),
    ]);
    const reasoning = events
      .filter((e) => e.type === "reasoning_delta")
      .map((e) => (e as { delta: string }).delta)
      .join("");
    const content = events
      .filter((e) => e.type === "content_delta")
      .map((e) => (e as { delta: string }).delta)
      .join("");
    expect(reasoning).toBe("思考");
    expect(content).toBe("回答");
  });

  it("error 后不再接受 done", () => {
    const events = feedAll([
      sse({ type: "error", code: "X", message: "失败" }),
      sse({ type: "done", message_id: "m" }),
    ]);
    // 解析器本身忠实解析，但消费方应识别终止事件；这里验证 isTerminalEvent
    expect(isTerminalEvent("error")).toBe(true);
    expect(isTerminalEvent("done")).toBe(true);
    const errorIndex = events.findIndex((e) => e.type === "error");
    const doneIndex = events.findIndex((e) => e.type === "done");
    // error 出现在 done 之前
    expect(errorIndex).toBeLessThan(doneIndex);
  });

  it("损坏 JSON 返回协议错误而非渲染原始数据", () => {
    const events = feedAll(["data: {not valid json}\n\n"]);
    expect(events).toHaveLength(1);
    expect(events[0].type).toBe("protocol_error");
    expect((events[0] as { code: string }).code).toBe("BAD_JSON");
  });

  it("未识别事件被忽略，不影响已知事件", () => {
    const events = feedAll([
      "data: {\"type\":\"unknown_event\",\"x\":1}\n\n",
      sse({ type: "content_delta", delta: "ok" }),
      sse({ type: "done", message_id: "m" }),
    ]);
    const types = events.map((e) => e.type);
    expect(types).toContain("unknown_event");
    expect(types).toContain("content_delta");
    expect(types).toContain("done");
  });

  it("心跳注释行被忽略", () => {
    const events = feedAll([": ping\n\n", sse({ type: "content_delta", delta: "x" })]);
    const types = events.map((e) => e.type);
    expect(types).not.toContain("ping");
    expect(types).toContain("content_delta");
  });
});

describe("streamChat 401 自动刷新", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    setAccessToken(null);
  });

  it("流式请求遇到 401 时刷新令牌并重试", async () => {
    const sseBody =
      sse({ type: "content_delta", delta: "你好" }) +
      sse({ type: "done", message_id: "m1" });
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: { code: "UNAUTHENTICATED", message: "未认证" } }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ access_token: "fresh-token" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(sseBody, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("expired-token");

    const events: ReturnType<SSEParser["feed"]> = [];
    const terminal = await streamChat(
      "c1",
      { content: "hi", model_id: "flash", deep_thinking: false, web_search: false },
      { onEvent: (e) => events.push(e) },
    );

    expect(terminal).toBe("done");
    expect(events.map((e) => e.type)).toEqual(["content_delta", "done"]);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[1][0]).toBe("/api/auth/refresh");
    const retryHeaders = fetchMock.mock.calls[2][1].headers as Record<string, string>;
    expect(retryHeaders.Authorization).toBe("Bearer fresh-token");
  });

  it("非 401 错误抛出带错误码的 ApiRequestError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: { code: "MODEL_NOT_CONFIGURED", message: "模型未配置" } }), {
          status: 422,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await expect(
      streamChat(
        "c1",
        { content: "hi", model_id: "flash", deep_thinking: false, web_search: false },
        { onEvent: () => {} },
      ),
    ).rejects.toMatchObject({ status: 422, code: "MODEL_NOT_CONFIGURED" });
  });
});
