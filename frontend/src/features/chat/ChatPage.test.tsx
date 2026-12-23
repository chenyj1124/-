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
  vi.mocked(useStreamingChat).mockReturnValue({
    send,
    stop: vi.fn(),
    streaming: false,
  });
  return { send };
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
});
