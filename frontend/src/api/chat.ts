import type { ChatRequest, ChatStreamEvent } from "../types";
import {
  getAccessToken,
  parseError,
  refreshAccessToken,
} from "./client";

/**
 * 增量 SSE 解析器：接受任意字节/文本分块，按空行分帧，解析 event/data。
 * 支持多字节 UTF-8 跨块切分；损坏 JSON 产出协议错误事件而非原始数据。
 */
export class SSEParser {
  private buffer = "";

  /** feed 一段文本（已解码），返回本次完整解析出的事件。 */
  feed(chunk: string): ChatStreamEvent[] {
    // 统一换行符，兼容 CRLF
    this.buffer += chunk.replace(/\r\n/g, "\n");
    const events: ChatStreamEvent[] = [];
    let idx: number;
    while ((idx = this.buffer.indexOf("\n\n")) !== -1) {
      const frame = this.buffer.slice(0, idx);
      this.buffer = this.buffer.slice(idx + 2);
      const event = parseFrame(frame);
      if (event !== null) events.push(event);
    }
    return events;
  }

  /** 收尾：解析缓冲区中可能残留的最后一帧。 */
  flush(): ChatStreamEvent[] {
    if (this.buffer.trim() === "") {
      this.buffer = "";
      return [];
    }
    const frame = this.buffer;
    this.buffer = "";
    const event = parseFrame(frame);
    return event !== null ? [event] : [];
  }
}

function parseFrame(frame: string): ChatStreamEvent | null {
  let data = "";
  const lines = frame.replace(/\r\n/g, "\n").split("\n");
  for (const line of lines) {
    if (line.startsWith(":")) continue; // 注释/心跳，忽略
    if (line.startsWith("data:")) {
      data += line.slice(5).trimStart();
    }
    // 忽略 event: 行（我们统一用 data 里的 type 字段）
  }
  if (data === "") return null;
  if (data === "[DONE]") return null;
  try {
    const obj = JSON.parse(data) as ChatStreamEvent;
    if (typeof obj.type !== "string") {
      return { type: "protocol_error", code: "BAD_EVENT", message: "事件缺少 type 字段" };
    }
    return obj;
  } catch {
    return { type: "protocol_error", code: "BAD_JSON", message: "协议数据损坏" };
  }
}

export function isTerminalEvent(type: string): boolean {
  return type === "done" || type === "error" || type === "protocol_error";
}

export interface StreamChatOptions {
  onEvent: (event: ChatStreamEvent) => void;
  signal?: AbortSignal;
}

/**
 * 发起认证的 POST SSE 请求，逐事件回调。返回终止事件的类型。
 * 使用 fetch + ReadableStream（EventSource 不支持 POST）。
 */
export async function streamChat(
  conversationId: string,
  body: ChatRequest,
  options: StreamChatOptions,
): Promise<string> {
  const open = (token: string | null) =>
    fetch(`/api/conversations/${conversationId}/messages/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token ?? ""}`,
      },
      body: JSON.stringify(body),
      credentials: "include",
      signal: options.signal,
    });

  let response = await open(getAccessToken());
  if (response.status === 401 && !options.signal?.aborted) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      response = await open(newToken);
    }
  }

  if (!response.ok || !response.body) {
    throw await parseError(response);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SSEParser();
  let terminal = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    const text = decoder.decode(value, { stream: true });
    for (const event of parser.feed(text)) {
      options.onEvent(event);
      if (isTerminalEvent(event.type) && !terminal) {
        terminal = event.type;
      }
    }
  }
  for (const event of parser.flush()) {
    options.onEvent(event);
    if (isTerminalEvent(event.type) && !terminal) {
      terminal = event.type;
    }
  }
  return terminal;
}
