import { useCallback, useEffect, useRef, useState } from "react";

import { streamChat } from "../../api/chat";
import { ApiRequestError } from "../../api/client";
import type { ChatStreamEvent, Message } from "../../types";

export interface SendOptions {
  modelId: string;
  deepThinking: boolean;
  webSearch: boolean;
}

type Updater = (prev: Message[]) => Message[];

function classifyError(error: unknown): string {
  if (error instanceof ApiRequestError) {
    return error.code || `HTTP_${error.status}`;
  }
  if (error instanceof Error && error.name === "TypeError") {
    return "NETWORK_ERROR";
  }
  return "STREAM_ERROR";
}

/**
 * 管理流式聊天的发送、追加缓冲（requestAnimationFrame 合并渲染）、
 * 停止、失败重试与会话隔离。assistant 消息的 content/reasoning 通过追加 ref 缓冲，
 * 每帧 flush 一次到外部状态。
 */
export function useStreamingChat(
  conversationId: string,
  _messages: Message[],
  onChange: (updater: Updater) => void,
) {
  const [streaming, setStreaming] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  // 记录当前流所属会话，防止旧流事件写入新会话
  const conversationRef = useRef<string>(conversationId);
  const activeAssistantRef = useRef<string | null>(null);
  const lastRequestRef = useRef<{ content: string; options: SendOptions } | null>(
    null,
  );

  // rAF 追加缓冲
  const pendingRef = useRef<{ reasoning: string; content: string }>({
    reasoning: "",
    content: "",
  });
  const rafRef = useRef<number | null>(null);

  const flushPending = useCallback(() => {
    const assistantId = activeAssistantRef.current;
    const { reasoning, content } = pendingRef.current;
    if (assistantId && (reasoning || content)) {
      onChange((prev) =>
        prev.map((m) => {
          if (m.id !== assistantId) return m;
          return {
            ...m,
            reasoning_content:
              reasoning.length > 0
                ? (m.reasoning_content ?? "") + reasoning
                : m.reasoning_content,
            content: content.length > 0 ? m.content + content : m.content,
          };
        }),
      );
    }
    pendingRef.current = { reasoning: "", content: "" };
    rafRef.current = null;
  }, [onChange]);

  const scheduleFlush = useCallback(() => {
    if (rafRef.current === null) {
      rafRef.current = requestAnimationFrame(flushPending);
    }
  }, [flushPending]);

  // 会话切换时取消旧流并重置
  useEffect(() => {
    if (conversationRef.current !== conversationId) {
      conversationRef.current = conversationId;
      abortRef.current?.abort();
      abortRef.current = null;
      activeAssistantRef.current = null;
      lastRequestRef.current = null;
      setStreaming(false);
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      pendingRef.current = { reasoning: "", content: "" };
    }
  }, [conversationId]);

  // 卸载时清理
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, []);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
  }, []);

  const send = useCallback(
    async (content: string, options: SendOptions) => {
      if (streaming || content.trim() === "") return;

      const conversationIdAtSend = conversationId;
      conversationRef.current = conversationIdAtSend;
      lastRequestRef.current = { content, options };

      // 用户消息立即上屏
      const userMessage: Message = {
        id: `local-user-${Date.now()}`,
        conversation_id: conversationIdAtSend,
        role: "user",
        content,
        reasoning_content: null,
        model_id: options.modelId,
        status: "completed",
        sources: null,
        search_status: null,
        search_notice: null,
        error_code: null,
        created_at: new Date().toISOString(),
      };
      // assistant 占位
      const assistantId = `local-assistant-${Date.now()}`;
      const assistantMessage: Message = {
        id: assistantId,
        conversation_id: conversationIdAtSend,
        role: "assistant",
        content: "",
        reasoning_content: null,
        model_id: options.modelId,
        status: "streaming",
        sources: null,
        search_status: null,
        search_notice: null,
        error_code: null,
        created_at: new Date().toISOString(),
      };
      activeAssistantRef.current = assistantId;
      onChange((prev) => [...prev, userMessage, assistantMessage]);
      setStreaming(true);

      const controller = new AbortController();
      abortRef.current = controller;

      const markFailed = (errorCode: string) => {
        flushPending();
        onChange((prev) =>
          prev.map((m) =>
            m.id === activeAssistantRef.current
              ? { ...m, status: "failed", error_code: errorCode }
              : m,
          ),
        );
      };

      const handleEvent = (event: ChatStreamEvent) => {
        // 会话隔离：旧流事件不能写入新会话
        if (conversationRef.current !== conversationIdAtSend) return;
        switch (event.type) {
          case "ready":
            // 用后端返回的真实 ID 替换本地占位
            onChange((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, id: event.assistant_message_id }
                  : m,
              ),
            );
            activeAssistantRef.current = event.assistant_message_id;
            break;
          case "reasoning_delta":
            pendingRef.current.reasoning += event.delta;
            scheduleFlush();
            break;
          case "content_delta":
            pendingRef.current.content += event.delta;
            scheduleFlush();
            break;
          case "search_result":
            onChange((prev) =>
              prev.map((m) =>
                m.id === activeAssistantRef.current
                  ? {
                      ...m,
                      sources: event.sources,
                      search_status: event.status ?? null,
                      search_notice: event.notice ?? null,
                    }
                  : m,
              ),
            );
            break;
          case "search_failed":
            onChange((prev) =>
              prev.map((m) =>
                m.id === activeAssistantRef.current
                  ? {
                      ...m,
                      search_status: "failed",
                      search_notice: event.notice,
                    }
                  : m,
              ),
            );
            break;
          case "done":
            flushPending();
            onChange((prev) =>
              prev.map((m) =>
                m.id === activeAssistantRef.current
                  ? { ...m, status: "completed" }
                  : m,
              ),
            );
            break;
          case "error":
          case "protocol_error":
            markFailed(event.code);
            break;
        }
      };

      try {
        const terminal = await streamChat(
          conversationIdAtSend,
          {
            content,
            model_id: options.modelId,
            deep_thinking: options.deepThinking,
            web_search: options.webSearch,
          },
          { onEvent: handleEvent, signal: controller.signal },
        );
        // 仅主动停止/切换会话导致的中断才标记 stopped
        if (terminal === "" && controller.signal.aborted) {
          flushPending();
          onChange((prev) =>
            prev.map((m) =>
              m.id === activeAssistantRef.current
                ? { ...m, status: "stopped" }
                : m,
            ),
          );
        } else if (terminal === "") {
          markFailed("STREAM_INTERRUPTED");
        }
      } catch (error) {
        const aborted =
          controller.signal.aborted ||
          (error instanceof DOMException && error.name === "AbortError");
        if (aborted) {
          flushPending();
          onChange((prev) =>
            prev.map((m) =>
              m.id === activeAssistantRef.current
                ? { ...m, status: "stopped" }
                : m,
            ),
          );
        } else {
          markFailed(classifyError(error));
        }
      } finally {
        flushPending();
        setStreaming(false);
        abortRef.current = null;
      }
    },
    [streaming, conversationId, onChange, scheduleFlush, flushPending],
  );

  const retry = useCallback(() => {
    const last = lastRequestRef.current;
    if (streaming || !last) return;
    void send(last.content, last.options);
  }, [send, streaming]);

  return { send, stop, retry, streaming };
}
