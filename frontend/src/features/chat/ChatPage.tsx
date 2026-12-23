import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { logout, me } from "../../api/auth";
import {
  createConversation,
  deleteConversation,
  listConversations,
  renameConversation,
} from "../../api/conversations";
import type { Conversation, User } from "../../types";
import ConversationSidebar from "./ConversationSidebar";

export default function ChatPage() {
  const navigate = useNavigate();
  const [user, setUser] = useState<User | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    Promise.all([me(), listConversations()]).then(([currentUser, list]) => {
      if (cancelled) return;
      setUser(currentUser);
      setConversations(list);
      if (list.length > 0) setActiveId(list[0].id);
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleNew() {
    const created = await createConversation();
    setConversations((prev) => [created, ...prev]);
    setActiveId(created.id);
  }

  async function handleRename(id: string, title: string) {
    const updated = await renameConversation(id, title);
    setConversations((prev) =>
      prev.map((c) => (c.id === id ? updated : c)),
    );
  }

  async function handleDelete(id: string) {
    await deleteConversation(id);
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (activeId === id) {
      setActiveId(null);
    }
  }

  async function handleLogout() {
    await logout();
    navigate("/login");
  }

  if (loading) {
    return <div className="loading">加载中…</div>;
  }

  return (
    <div className="chat-layout">
      <ConversationSidebar
        conversations={conversations}
        activeId={activeId}
        onNew={handleNew}
        onSelect={setActiveId}
        onRename={handleRename}
        onDelete={handleDelete}
      />

      <main className="chat-main">
        <header className="chat-header">
          <span className="chat-title">
            {conversations.find((c) => c.id === activeId)?.title ?? "新会话"}
          </span>
          <div className="chat-header-actions">
            <span className="chat-user">{user?.username}</span>
            <button onClick={handleLogout}>退出</button>
          </div>
        </header>

        <div className="chat-body">
          <p className="chat-placeholder">
            {activeId
              ? "会话已就绪，对话能力将在后续任务中启用"
              : "点击左侧「新建会话」开始"}
          </p>
        </div>
      </main>
    </div>
  );
}
