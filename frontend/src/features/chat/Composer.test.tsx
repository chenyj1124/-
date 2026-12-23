import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import Composer from "./Composer";

const FLASH_MODEL = {
  id: "flash",
  display_name: "Flash",
  supports_reasoning: true,
  upstream_id: "mock-flash",
  available: true,
};

const CHAT_MODEL = {
  ...FLASH_MODEL,
  id: "deepseek-chat",
  display_name: "DeepSeek Chat",
  supports_reasoning: false,
};

function renderComposer(
  model: typeof FLASH_MODEL,
  onDeepThinkingChange = vi.fn(),
) {
  render(
    <Composer
      streaming={false}
      model={model}
      models={[model]}
      selectedModel={model.id}
      deepThinking={false}
      webSearch={false}
      onDeepThinkingChange={onDeepThinkingChange}
      onWebSearchChange={vi.fn()}
      onModelChange={vi.fn()}
      onNew={vi.fn()}
      onSend={vi.fn()}
      onStop={vi.fn()}
    />,
  );
  return { onDeepThinkingChange };
}

describe("Composer 深度思考开关", () => {
  it("Flash 支持深度思考时开关可勾选", async () => {
    const { onDeepThinkingChange } = renderComposer(FLASH_MODEL);
    const checkbox = screen.getByRole("checkbox", { name: /深度思考/ });

    expect(checkbox).toBeEnabled();
    expect(screen.queryByText("（当前模型不支持）")).not.toBeInTheDocument();
    await userEvent.click(checkbox);
    expect(onDeepThinkingChange).toHaveBeenCalledWith(true);
  });

  it("不支持推理的模型仍禁用深度思考开关", () => {
    renderComposer(CHAT_MODEL);
    expect(screen.getByRole("checkbox", { name: /深度思考/ })).toBeDisabled();
    expect(screen.getByText("（当前模型不支持）")).toBeInTheDocument();
  });
});
