import { useState } from "react";
import type { Message } from "../../types";
import MarkdownContent from "./MarkdownContent";

interface MessageListProps {
  messages: Message[];
}

export default function MessageList({ messages }: MessageListProps) {
  return (
    <div className="message-list">
      {messages.map((message) => (
        <MessageItem key={message.id} message={message} />
      ))}
    </div>
  );
}

function MessageItem({ message }: { message: Message }) {
  const [reasoningOpen, setReasoningOpen] = useState(false);

  if (message.role === "user") {
    return (
      <div className="message user-message">
        <div className="message-content">{message.content}</div>
      </div>
    );
  }

  return (
    <div className="message assistant-message">
      {message.reasoning_content && (
        <div className="reasoning-block">
          <button
            className="reasoning-toggle"
            onClick={() => setReasoningOpen((v) => !v)}
          >
            {reasoningOpen ? "▾ 收起思考" : "▸ 展开思考"}
          </button>
          {reasoningOpen && (
            <div className="reasoning-content">{message.reasoning_content}</div>
          )}
        </div>
      )}

      {message.search_notice && (
        <div
          className={`search-notice ${message.search_status === "failed" ? "search-notice-error" : ""}`}
          role="status"
        >
          ⚠ {message.search_notice}
        </div>
      )}

      {message.sources && message.sources.length > 0 && (
        <div className="sources-block">
          <span className="sources-title">联网来源（与正文 [编号] 对应）</span>
          <ul className="sources-list">
            {message.sources.map((source, i) => (
              <li key={i}>
                <span className="source-index">[{i + 1}]</span>{" "}
                <a
                  href={source.url}
                  target="_blank"
                  rel="noopener noreferrer nofollow"
                >
                  {source.title}
                </a>
                {source.snippet && (
                  <span className="source-snippet"> — {source.snippet}</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {message.status === "streaming" && message.content === "" ? (
        <div className="streaming-indicator">正在思考…</div>
      ) : (
        <div className="message-content">
          <MarkdownContent content={message.content} />
        </div>
      )}

      {message.status === "stopped" && (
        <div className="message-status">已停止生成</div>
      )}
      {message.status === "failed" && (
        <div className="message-status error">生成失败{message.error_code ? `（${message.error_code}）` : ""}</div>
      )}
    </div>
  );
}
