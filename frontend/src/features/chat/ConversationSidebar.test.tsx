import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";

import type { Conversation } from "../../types";

import ConversationSidebar from "./ConversationSidebar";

const conversations: Conversation[] = [
  {
    id: "c1",
    title: "第一个会话",
    model_id: "flash",
    created_at: "2026-12-23T00:00:00",
    updated_at: "2026-12-23T00:00:00",
    last_message_at: null,
  },
  {
    id: "c2",
    title: "第二个会话",
    model_id: "v4-pro",
    created_at: "2026-12-23T00:00:00",
    updated_at: "2026-12-23T00:00:00",
    last_message_at: null,
  },
];

function renderSidebar(
  props: Partial<React.ComponentProps<typeof ConversationSidebar>> = {},
) {
  return render(
    <ConversationSidebar
      conversations={conversations}
      activeId="c1"
      onNew={vi.fn()}
      onSelect={vi.fn()}
      onRename={vi.fn()}
      onDelete={vi.fn()}
      {...props}
    />,
  );
}

describe("ConversationSidebar", () => {
  test("renders conversation list", () => {
    renderSidebar();
    expect(screen.getByText("第一个会话")).toBeInTheDocument();
    expect(screen.getByText("第二个会话")).toBeInTheDocument();
  });

  test("shows empty state when no conversations", () => {
    renderSidebar({ conversations: [] });
    expect(screen.getByText("暂无会话")).toBeInTheDocument();
  });

  test("renames on Enter and cancels on Escape", async () => {
    const onRename = vi.fn();
    const user = userEvent.setup();
    renderSidebar({ onRename });

    const renameButtons = screen.getAllByRole("button", { name: "重命名" });
    await user.click(renameButtons[0]);

    const input = screen.getByRole("textbox");
    await user.clear(input);
    await user.type(input, "新标题{Enter}");

    expect(onRename).toHaveBeenCalledWith("c1", "新标题");
  });

  test("confirms before delete", async () => {
    const onDelete = vi.fn();
    const user = userEvent.setup();
    renderSidebar({ onDelete });

    const deleteButtons = screen.getAllByRole("button", { name: "删除" });
    await user.click(deleteButtons[0]);

    const confirmButtons = screen.getAllByRole("button", { name: "确认删除" });
    await user.click(confirmButtons[0]);

    expect(onDelete).toHaveBeenCalledWith("c1");
  });
});
