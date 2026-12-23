import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Message } from "../../types";
import { ApiRequestError } from "../../api/client";
import { useStreamingChat } from "./useStreamingChat";

// mock 流式客户端
vi.mock("../../api/chat", () => {
  return {
    streamChat: vi.fn(),
  };
});

import { streamChat } from "../../api/chat";

const mockedStreamChat = vi.mocked(streamChat);

describe("useStreamingChat", () => {
  beforeEach(() => {
    mockedStreamChat.mockReset();
  });
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("用户消息立即上屏，assistant delta 追加", async () => {
    mockedStreamChat.mockImplementation(async (_id, _body, opts) => {
      opts.onEvent({ type: "ready", conversation_id: "c1", user_message_id: "u1", assistant_message_id: "a1", model_id: "flash" });
      opts.onEvent({ type: "content_delta", delta: "你" });
      opts.onEvent({ type: "content_delta", delta: "好" });
      opts.onEvent({ type: "done", message_id: "a1" });
      return "done";
    });

    let messages: Message[] = [];
    const onChange = (fn: (prev: Message[]) => Message[]) => {
      messages = fn(messages);
    };

    const { result } = renderHook(() =>
      useStreamingChat("c1", messages, onChange),
    );

    await act(async () => {
      await result.current.send("你好", { modelId: "flash", deepThinking: false, webSearch: false });
    });

    await waitFor(() => {
      expect(messages.length).toBe(2);
    });
    // 用户消息 + assistant 消息
    expect(messages[0].role).toBe("user");
    expect(messages[0].content).toBe("你好");
    expect(messages[1].role).toBe("assistant");
    expect(messages[1].content).toBe("你好");
    expect(messages[1].status).toBe("completed");
  });

  it("停止后状态为 stopped", async () => {
    mockedStreamChat.mockImplementation(async (_id, _body, opts) => {
      const signal = opts.signal as AbortSignal;
      opts.onEvent({ type: "content_delta", delta: "部分" });
      // 模拟真实 fetch：abort 时 reject
      return new Promise<string>((_resolve, reject) => {
        signal.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    });

    let messages: Message[] = [];
    const onChange = (fn: (prev: Message[]) => Message[]) => {
      messages = fn(messages);
    };
    const { result } = renderHook(() =>
      useStreamingChat("c1", messages, onChange),
    );

    const sendPromise = act(async () => {
      await result.current.send("问题", { modelId: "flash", deepThinking: false, webSearch: false });
    });
    // 立即停止
    act(() => {
      result.current.stop();
    });
    await sendPromise;

    const assistant = messages.find((m) => m.role === "assistant");
    expect(assistant?.status).toBe("stopped");
    expect(assistant?.content).toBe("部分");
  });

  it("错误保留部分消息", async () => {
    mockedStreamChat.mockImplementation(async (_id, _body, opts) => {
      opts.onEvent({ type: "content_delta", delta: "部分内容" });
      opts.onEvent({ type: "error", code: "X", message: "失败", retryable: false });
      return "error";
    });

    let messages: Message[] = [];
    const onChange = (fn: (prev: Message[]) => Message[]) => {
      messages = fn(messages);
    };
    const { result } = renderHook(() =>
      useStreamingChat("c1", messages, onChange),
    );

    await act(async () => {
      await result.current.send("问题", { modelId: "flash", deepThinking: false, webSearch: false });
    });

    const assistant = messages.find((m) => m.role === "assistant");
    expect(assistant?.content).toBe("部分内容");
    expect(assistant?.status).toBe("failed");
    expect(assistant?.error_code).toBe("X");
  });

  it("网络错误标记为 failed 而非 stopped，并提供重试", async () => {
    mockedStreamChat.mockRejectedValueOnce(new TypeError("Failed to fetch"));

    let messages: Message[] = [];
    const onChange = (fn: (prev: Message[]) => Message[]) => {
      messages = fn(messages);
    };
    const { result } = renderHook(() =>
      useStreamingChat("c1", messages, onChange),
    );

    await act(async () => {
      await result.current.send("问题", { modelId: "flash", deepThinking: false, webSearch: false });
    });
    let assistant = messages.find((m) => m.role === "assistant");
    expect(assistant?.status).toBe("failed");
    expect(assistant?.error_code).toBe("NETWORK_ERROR");

    mockedStreamChat.mockImplementationOnce(async (_id, _body, opts) => {
      opts.onEvent({ type: "content_delta", delta: "重试成功" });
      opts.onEvent({ type: "done", message_id: "a2" });
      return "done";
    });
    await act(async () => {
      result.current.retry();
      await Promise.resolve();
    });
    await waitFor(() => {
      const assistants = messages.filter((m) => m.role === "assistant");
      expect(assistants[assistants.length - 1].status).toBe("completed");
    });
    const assistants = messages.filter((m) => m.role === "assistant");
    expect(assistants[assistants.length - 1].content).toBe("重试成功");
  });

  it("HTTP 错误保留后端错误码并标记 failed", async () => {
    mockedStreamChat.mockRejectedValueOnce(
      new ApiRequestError(422, "MODEL_NOT_CONFIGURED", "模型未配置"),
    );

    let messages: Message[] = [];
    const onChange = (fn: (prev: Message[]) => Message[]) => {
      messages = fn(messages);
    };
    const { result } = renderHook(() =>
      useStreamingChat("c1", messages, onChange),
    );

    await act(async () => {
      await result.current.send("问题", { modelId: "flash", deepThinking: false, webSearch: false });
    });

    const assistant = messages.find((m) => m.role === "assistant");
    expect(assistant?.status).toBe("failed");
    expect(assistant?.error_code).toBe("MODEL_NOT_CONFIGURED");
  });

  it("切换会话时取消旧流", async () => {
    let aborted = false;
    mockedStreamChat.mockImplementation(async (_id, _body, opts) => {
      const signal = opts.signal as AbortSignal;
      signal.addEventListener("abort", () => {
        aborted = true;
      });
      opts.onEvent({ type: "content_delta", delta: "旧会话内容" });
      return new Promise<string>((_resolve, reject) => {
        signal.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    });

    let messages: Message[] = [];
    const onChange = (fn: (prev: Message[]) => Message[]) => {
      messages = fn(messages);
    };
    const { result, rerender } = renderHook(
      ({ convId }) => useStreamingChat(convId, messages, onChange),
      { initialProps: { convId: "c1" } },
    );

    // 启动发送，但不 await（避免 act 死锁）
    let sendPromise!: Promise<void>;
    act(() => {
      sendPromise = result.current.send("问题", { modelId: "flash", deepThinking: false, webSearch: false });
    });

    // 切换会话，触发旧流取消
    act(() => {
      rerender({ convId: "c2" });
    });

    await waitFor(() => {
      expect(aborted).toBe(true);
    });
    await sendPromise;
  });
});
