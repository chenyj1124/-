import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, test, vi } from "vitest";

import * as authApi from "../../api/auth";
import * as conversationsApi from "../../api/conversations";
import * as modelsApi from "../../api/models";
import type { Conversation, ModelInfo } from "../../types";
import { useStreamingChat } from "./useStreamingChat";

vi.mock("../../api/auth", () => ({
  me: vi.fn(),
  logout: vi.fn(),
  consumePendingConversation: vi.fn(),
}));

vi.mock("../../api/conversations", () => ({
  listConversations: vi.fn(),
  createConversation: vi.fn(),
  renameConversation: vi.fn(),
  deleteConversation: vi.fn(),
  listMessages: vi.fn().mockResolvedValue([]),
}));

vi.mock("../../api/models", () => ({
  listModels: vi.fn(),
}));

vi.mock("./useStreamingChat", () => ({
  useStreamingChat: vi.fn(),
}));

import ChatPage from "./ChatPage";

const OLD: Conversation = {
  id: "old-1",
  title: "上一次的历史会话",
  model_id: "flash",
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
  last_message_at: "2026-12-23T00:00:00Z",
};

const FRESH: Conversation = {
  id: "fresh-1",
  title: "新会话",
  model_id: "flash",
  created_at: "2026-12-23T01:00:00Z",
  updated_at: "2026-12-23T01:00:00Z",
  last_message_at: null,
};

const MODELS: ModelInfo[] = [
  {
    id: "flash",
    display_name: "Flash",
    supports_reasoning: false,
    upstream_id: "mock-flash",
    available: true,
  },
];

function setup(pending: authApi.PendingLoginConversation | null) {
  sessionStorage.clear();
  vi.mocked(authApi.me).mockResolvedValue({
    id: 7,
    username: "alice",
    email: "alice@example.com",
  });
  vi.mocked(authApi.consumePendingConversation).mockReturnValue(pending);
  vi.mocked(conversationsApi.listConversations).mockResolvedValue([OLD, FRESH]);
  vi.mocked(conversationsApi.listMessages).mockResolvedValue([]);
  vi.mocked(modelsApi.listModels).mockResolvedValue(MODELS);
  const send = vi.fn();
  const retry = vi.fn();
  vi.mocked(useStreamingChat).mockReturnValue({
    send,
    stop: vi.fn(),
    retry,
    streaming: false,
  });
  return { send, retry };
}

function renderChatPage() {
  return render(
    <MemoryRouter initialEntries={["/chat"]}>
      <ChatPage />
    </MemoryRouter>,
  );
}

describe("ChatPage 登录后会话管理", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  test("登录成功后默认切换到本次新建空白会话，输入发送至该会话，历史会话保留", async () => {
    const { send } = setup({ id: FRESH.id, source: "login" });
    const user = userEvent.setup();
    renderChatPage();

    await waitFor(() => {
      expect(document.querySelector(".chat-title")).toHaveTextContent("新会话");
    });
    expect(screen.getByText("上一次的历史会话")).toBeInTheDocument();
    expect(conversationsApi.createConversation).not.toHaveBeenCalled();
    expect(useStreamingChat).toHaveBeenCalledWith(
      FRESH.id,
      expect.anything(),
      expect.anything(),
    );

    await user.type(screen.getByPlaceholderText(/输入消息/), "你好");
    await user.click(screen.getByRole("button", { name: "发送" }));
    expect(send).toHaveBeenCalledWith("你好", expect.anything());
    expect(useStreamingChat).toHaveBeenLastCalledWith(
      FRESH.id,
      expect.anything(),
      expect.anything(),
    );
    // 发送后当前会话置顶，与后端最近活动排序一致
    const sidebarTitles = Array.from(
      document.querySelectorAll(".conversation-title"),
    ).map((el) => el.textContent);
    expect(sidebarTitles[0]).toBe("新会话");
  });

  test("刷新恢复时沿用用户当前选中的会话，不新建会话", async () => {
    setup({ id: FRESH.id, source: "refresh" });
    sessionStorage.setItem("deepseek.activeConversation.7", OLD.id);
    renderChatPage();

    await waitFor(() => {
      expect(useStreamingChat).toHaveBeenCalledWith(
        OLD.id,
        expect.anything(),
        expect.anything(),
      );
    });
    expect(conversationsApi.createConversation).not.toHaveBeenCalled();
  });

  test("刷新恢复且无本地选择时默认进入本次登录的会话", async () => {
    setup({ id: FRESH.id, source: "refresh" });
    renderChatPage();

    await waitFor(() => {
      expect(useStreamingChat).toHaveBeenCalledWith(
        FRESH.id,
        expect.anything(),
        expect.anything(),
      );
    });
    expect(conversationsApi.createConversation).not.toHaveBeenCalled();
  });

  test("初始化加载失败展示错误并可重试恢复", async () => {
    setup({ id: FRESH.id, source: "login" });
    vi.mocked(authApi.me).mockRejectedValueOnce(new Error("网络不可用"));
    const user = userEvent.setup();
    renderChatPage();

    expect(await screen.findByText("加载失败：网络不可用")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "重试" }));

    await waitFor(() => {
      expect(document.querySelector(".chat-title")).toHaveTextContent("新会话");
    });
    expect(screen.queryByText("加载失败：网络不可用")).not.toBeInTheDocument();
  });

  test("历史消息加载失败展示错误并可重试", async () => {
    setup({ id: FRESH.id, source: "login" });
    vi.mocked(conversationsApi.listMessages).mockRejectedValueOnce(
      new Error("消息接口异常"),
    );
    const user = userEvent.setup();
    renderChatPage();

    expect(await screen.findByText("消息加载失败：消息接口异常")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "重试" }));

    await waitFor(() => {
      expect(screen.queryByText(/消息加载失败/)).not.toBeInTheDocument();
    });
  });

  test("新建、重命名、删除失败展示错误提示", async () => {
    setup({ id: FRESH.id, source: "login" });
    vi.mocked(conversationsApi.createConversation).mockRejectedValueOnce(
      new Error("创建失败"),
    );
    vi.mocked(conversationsApi.renameConversation).mockRejectedValueOnce(
      new Error("重命名失败"),
    );
    vi.mocked(conversationsApi.deleteConversation).mockRejectedValueOnce(
      new Error("删除失败"),
    );
    const user = userEvent.setup();
    renderChatPage();
    await waitFor(() => {
      expect(document.querySelector(".chat-title")).toHaveTextContent("新会话");
    });

    await user.click(screen.getByRole("button", { name: "+ 新建会话" }));
    expect(await screen.findByText("创建失败")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "关闭" }));

    await user.click(screen.getAllByRole("button", { name: "重命名" })[0]);
    const input = document.querySelector(".rename-input") as HTMLInputElement;
    await user.clear(input);
    await user.type(input, "新标题{Enter}");
    expect(await screen.findByText("重命名失败")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "关闭" }));

    await user.click(screen.getAllByRole("button", { name: "删除" })[0]);
    await user.click(screen.getByRole("button", { name: "确认删除" }));
    expect(await screen.findByText("删除失败")).toBeInTheDocument();
  });

  test("失败消息提供重试入口", async () => {
    const { retry } = setup({ id: FRESH.id, source: "login" });
    vi.mocked(conversationsApi.listMessages).mockResolvedValueOnce([
      {
        id: "a-failed",
        conversation_id: FRESH.id,
        role: "assistant",
        content: "",
        reasoning_content: null,
        model_id: "flash",
        status: "failed",
        sources: null,
        search_status: null,
        search_notice: null,
        error_code: "NETWORK_ERROR",
        created_at: "2026-12-23T01:00:00Z",
      },
    ]);
    const user = userEvent.setup();
    renderChatPage();

    const retryButton = await screen.findByRole("button", { name: "重试" });
    await user.click(retryButton);
    expect(retry).toHaveBeenCalledTimes(1);
  });
});
