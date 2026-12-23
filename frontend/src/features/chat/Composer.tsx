import { useState } from "react";
import type { ModelInfo } from "../../types";

interface ComposerProps {
  streaming: boolean;
  model: ModelInfo | null;
  deepThinking: boolean;
  webSearch: boolean;
  onDeepThinkingChange: (v: boolean) => void;
  onWebSearchChange: (v: boolean) => void;
  onSend: (content: string) => void;
  onStop: () => void;
}

export default function Composer({
  streaming,
  model,
  deepThinking,
  webSearch,
  onDeepThinkingChange,
  onWebSearchChange,
  onSend,
  onStop,
}: ComposerProps) {
  const [value, setValue] = useState("");

  function handleSend() {
    const content = value.trim();
    if (content === "") return;
    onSend(content);
    setValue("");
  }

  const reasoningDisabled = model !== null && !model.supports_reasoning;

  return (
    <div className="composer">
      <div className="composer-toggles">
        <label className="toggle">
          <input
            type="checkbox"
            checked={deepThinking}
            disabled={reasoningDisabled}
            onChange={(e) => onDeepThinkingChange(e.target.checked)}
          />
          深度思考
          {reasoningDisabled && <span className="toggle-hint">（当前模型不支持）</span>}
        </label>
        <label className="toggle">
          <input
            type="checkbox"
            checked={webSearch}
            onChange={(e) => onWebSearchChange(e.target.checked)}
          />
          联网搜索
        </label>
      </div>

      <div className="composer-input-row">
        <textarea
          className="composer-input"
          value={value}
          placeholder="输入消息…（Enter 发送，Shift+Enter 换行）"
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSend();
            }
          }}
        />
        {streaming ? (
          <button className="send-button stop" onClick={onStop}>
            停止
          </button>
        ) : (
          <button
            className="send-button"
            onClick={handleSend}
            disabled={value.trim() === ""}
          >
            发送
          </button>
        )}
      </div>
    </div>
  );
}
