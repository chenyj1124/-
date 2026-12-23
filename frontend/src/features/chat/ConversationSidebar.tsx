import { useState } from "react";
import { BrandMark, PlusIcon } from "../../components/BrandMark";
import type { Conversation } from "../../types";

interface ConversationSidebarProps {
  conversations: Conversation[];
  activeId: string | null;
  onNew: () => void;
  onSelect: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onDelete: (id: string) => void;
}

export default function ConversationSidebar({
  conversations,
  activeId,
  onNew,
  onSelect,
  onRename,
  onDelete,
}: ConversationSidebarProps) {
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [confirmingDelete, setConfirmingDelete] = useState<string | null>(null);

  function startRename(conversation: Conversation) {
    setRenamingId(conversation.id);
    setRenameValue(conversation.title);
  }

  function commitRename() {
    if (renamingId && renameValue.trim()) {
      onRename(renamingId, renameValue.trim());
    }
    setRenamingId(null);
  }

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <span className="sidebar-brand">
          <BrandMark className="sidebar-mark" />
          DeepSeek
          <span className="preview-badge">预览版</span>
        </span>
        <button className="new-conversation" onClick={onNew}>
          <PlusIcon className="icon" />
          + 新建会话
        </button>
      </div>

      <ul className="conversation-list">
        {conversations.length === 0 && (
          <li className="empty-state">暂无会话</li>
        )}
        {conversations.map((conversation) => (
          <li
            key={conversation.id}
            className={
              conversation.id === activeId ? "conversation active" : "conversation"
            }
          >
            {renamingId === conversation.id ? (
              <input
                className="rename-input"
                value={renameValue}
                onChange={(e) => setRenameValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") commitRename();
                  if (e.key === "Escape") setRenamingId(null);
                }}
                onBlur={commitRename}
                autoFocus
              />
            ) : (
              <button
                className="conversation-title"
                onClick={() => onSelect(conversation.id)}
              >
                {conversation.title}
              </button>
            )}

            <div className="conversation-actions">
              {confirmingDelete === conversation.id ? (
                <button
                  className="confirm-delete"
                  onClick={() => {
                    onDelete(conversation.id);
                    setConfirmingDelete(null);
                  }}
                >
                  确认删除
                </button>
              ) : (
                <>
                  <button
                    aria-label="重命名"
                    onClick={() => startRename(conversation)}
                  >
                    重命名
                  </button>
                  <button
                    aria-label="删除"
                    onClick={() => setConfirmingDelete(conversation.id)}
                  >
                    删除
                  </button>
                </>
              )}
            </div>
          </li>
        ))}
      </ul>
    </aside>
  );
}
