import { useEffect, useRef, useState } from "react";
import {
  ArrowUpIcon,
  GlobeIcon,
  PlusIcon,
  SparkIcon,
  StopIcon,
} from "../../components/BrandMark";
import type { ModelInfo } from "../../types";
import ModelSelector from "./ModelSelector";

interface ComposerProps {
  streaming: boolean;
  model: ModelInfo | null;
  models: ModelInfo[];
  selectedModel: string;
  deepThinking: boolean;
  webSearch: boolean;
  onDeepThinkingChange: (v: boolean) => void;
  onWebSearchChange: (v: boolean) => void;
  onModelChange: (id: string) => void;
  onNew: () => void;
  onSend: (content: string) => void;
  onStop: () => void;
}

export default function Composer({
  streaming,
  model,
  models,
  selectedModel,
  deepThinking,
  webSearch,
  onDeepThinkingChange,
  onWebSearchChange,
  onModelChange,
  onNew,
  onSend,
  onStop,
}: ComposerProps) {
  const [value, setValue] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // 输入内容增多时输入框平滑增高，超出上限后内部滚动，避免卡片无限拉伸。
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [value]);

  function handleSend() {
    const content = value.trim();
    if (content === "") return;
    onSend(content);
    setValue("");
  }

  const reasoningDisabled = model !== null && !model.supports_reasoning;

  return (
    <div className="composer">
      <div className="composer-card">
        <textarea
          ref={textareaRef}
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

        <div className="composer-toolbar">
          <div className="composer-toolbar-left">
            <button
              type="button"
              className="composer-icon-button"
              aria-label="新建空白会话"
              title="新建会话"
              onClick={onNew}
            >
              <PlusIcon className="icon" />
            </button>
            <label
              className={`toggle-chip ${deepThinking ? "active" : ""} ${reasoningDisabled ? "disabled" : ""}`}
            >
              <input
                type="checkbox"
                checked={deepThinking}
                disabled={reasoningDisabled}
                onChange={(e) => onDeepThinkingChange(e.target.checked)}
              />
              <SparkIcon className="chip-icon" />
              <span>深度思考</span>
              {reasoningDisabled && (
                <span className="toggle-hint">（当前模型不支持）</span>
              )}
            </label>
            <label className={`toggle-chip ${webSearch ? "active" : ""}`}>
              <input
                type="checkbox"
                checked={webSearch}
                onChange={(e) => onWebSearchChange(e.target.checked)}
              />
              <GlobeIcon className="chip-icon" />
              <span>联网搜索</span>
            </label>
          </div>

          <div className="composer-toolbar-right">
            <ModelSelector
              models={models}
              selectedId={selectedModel}
              onSelect={onModelChange}
            />
            {streaming ? (
              <button
                type="button"
                className="send-button stop"
                aria-label="停止"
                title="停止生成"
                onClick={onStop}
              >
                <StopIcon className="icon" />
              </button>
            ) : (
              <button
                type="button"
                className="send-button"
                aria-label="发送"
                title="发送"
                onClick={handleSend}
                disabled={value.trim() === ""}
              >
                <ArrowUpIcon className="icon" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
