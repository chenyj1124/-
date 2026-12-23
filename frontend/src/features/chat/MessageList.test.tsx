import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Message } from "../../types";
import MessageList from "./MessageList";

function assistantMessage(overrides: Partial<Message> = {}): Message {
  return {
    id: "a1",
    conversation_id: "c1",
    role: "assistant",
    content: "根据资料 [1]，答案是 42。",
    reasoning_content: null,
    model_id: "v4-pro",
    status: "completed",
    sources: [
      { title: "官方答案", url: "https://example.com/answer", snippet: "答案是 42" },
      { title: "补充说明", url: "https://example.com/more", snippet: "详情见官方" },
    ],
    search_status: "ok",
    search_notice: null,
    error_code: null,
    created_at: "2026-12-23T00:00:00Z",
    ...overrides,
  };
}

describe("MessageList 联网来源与核验提示", () => {
  it("来源带编号并与正文引用对应", () => {
    render(<MessageList messages={[assistantMessage()]} />);
    expect(screen.getByText("[1]")).toBeTruthy();
    expect(screen.getByText("[2]")).toBeTruthy();
    expect(screen.getByRole("link", { name: "官方答案" }).getAttribute("href")).toBe(
      "https://example.com/answer",
    );
  });

  it("空结果或搜索失败时展示不确定性提示", () => {
    render(
      <MessageList
        messages={[
          assistantMessage({
            sources: null,
            search_status: "failed",
            search_notice: "联网搜索失败，回答未经核验",
          }),
        ]}
      />,
    );
    expect(screen.getByRole("status").textContent).toContain("联网搜索失败");
  });

  it("证据不足时展示提示条", () => {
    render(
      <MessageList
        messages={[
          assistantMessage({
            search_status: "weak",
            search_notice: "可核验来源较少，证据不足",
          }),
        ]}
      />,
    );
    expect(screen.getByRole("status").textContent).toContain("证据不足");
  });
});
