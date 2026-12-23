import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { consumePendingConversation, logout, me } from "../../api/auth";
import {
  createConversation,
  deleteConversation,
  listConversations,
  listMessages,
  renameConversation,
} from "../../api/conversations";
import { listModels } from "../../api/models";
import type { Conversation, Message, ModelInfo, User } from "../../types";
import Composer from "./Composer";
import ConversationSidebar from "./ConversationSidebar";
import MessageList from "./MessageList";
import ModelSelector from "./ModelSelector";
import { useStreamingChat } from "./useStreamingChat";

function activeStorageKey(userId: number) {
  return `deepseek.activeConversation.${userId}`;
}

export default function ChatPage() {
  const navigate = useNavigate();
  const [user, setUser] = useState<User | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState("flash");
  const [deepThinking, setDeepThinking] = useState(false);
  const [webSearch, setWebSearch] = useState(false);
  const [loading, setLoading] = useState(true);

  const onChangeMessages = useCallback((updater: (prev: Message[]) => Message[]) => {
    setMessages(updater);
  }, []);

  const { send, stop, streaming } = useStreamingChat(
    activeId ?? "",
    messages,
    onChangeMessages,
  );

  useEffect(() => {
    let cancelled = false;
    Promise.all([me(), listConversations(), listModels()]).then(
      ([currentUser, list, modelList]) => {
        if (cancelled) return;
        // 只在未被取消的挂载中消费，避免 StrictMode 双次挂载提前清空。
        const pending = consumePendingConversation();
        const validIds = new Set(list.map((c) => c.id));
        const storageKey = activeStorageKey(currentUser.id);
        const savedId = sessionStorage.getItem(storageKey);

        let initialId: string | null = null;
        if (pending?.source === "login" && pending.id && validIds.has(pending.id)) {
          // 每次成功登录默认选中本次新建的空白会话，而非上一次的旧会话。
          initialId = pending.id;
          sessionStorage.removeItem(storageKey);
        } else if (savedId && validIds.has(savedId)) {
          // 刷新页面时保持用户当前正在查看的会话。
          initialId = savedId;
        } else if (pending?.id && validIds.has(pending.id)) {
          initialId = pending.id;
        } else {
          initialId = list[0]?.id ?? null;
        }

        const initialConv = list.find((c) => c.id === initialId) ?? null;
        setUser(currentUser);
        setConversations(list);
        setModels(modelList);
        setActiveId(initialId);
        setSelectedModel(initialConv?.model_id ?? "flash");
        setLoading(false);
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  // 记录当前会话，页面刷新后恢复到用户手动选择的会话（不新建会话）。
  useEffect(() => {
    if (!user) return;
    const key = activeStorageKey(user.id);
    if (activeId) {
      sessionStorage.setItem(key, activeId);
    } else {
      sessionStorage.removeItem(key);
    }
  }, [activeId, user]);

  // 切换会话时加载历史消息
  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    listMessages(activeId).then((history) => {
      if (cancelled) return;
      setMessages(history);
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId]);

  // 切换会话时同步该会话的模型；新建会话保留用户当前模型选择，
  // 避免异步创建完成后覆盖用户刚做的选择。
  function handleSelect(id: string) {
    setActiveId(id);
    const conv = conversations.find((c) => c.id === id);
    if (conv) setSelectedModel(conv.model_id);
  }

  async function handleNew() {
    const created = await createConversation();
    setConversations((prev) => [created, ...prev]);
    setActiveId(created.id);
    setMessages([]);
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
      setMessages([]);
    }
  }

  async function handleLogout() {
    await logout();
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith("deepseek.activeConversation.")) {
        sessionStorage.removeItem(key);
      }
    }
    navigate("/login");
  }

  function handleSend(content: string) {
    if (!activeId) return;
    send(content, {
      modelId: selectedModel,
      deepThinking,
      webSearch,
    });
  }

  if (loading) {
    return <div className="loading">加载中…</div>;
  }

  const currentModel = models.find((m) => m.id === selectedModel) ?? null;

  return (
    <div className="chat-layout">
      <ConversationSidebar
        conversations={conversations}
        activeId={activeId}
        onNew={handleNew}
        onSelect={handleSelect}
        onRename={handleRename}
        onDelete={handleDelete}
      />

      <main className="chat-main">
        <header className="chat-header">
          <span className="chat-title">
            {conversations.find((c) => c.id === activeId)?.title ?? "新会话"}
          </span>
          <div className="chat-header-actions">
            <ModelSelector
              models={models}
              selectedId={selectedModel}
              onSelect={setSelectedModel}
            />
            <span className="chat-user">{user?.username}</span>
            <button onClick={handleLogout}>退出</button>
          </div>
        </header>

        <div className="chat-body">
          {activeId ? (
            <MessageList messages={messages} />
          ) : (
            <p className="chat-placeholder">点击左侧「新建会话」开始</p>
          )}
        </div>

        {activeId && (
          <Composer
            streaming={streaming}
            model={currentModel}
            deepThinking={deepThinking}
            webSearch={webSearch}
            onDeepThinkingChange={setDeepThinking}
            onWebSearchChange={setWebSearch}
            onSend={handleSend}
            onStop={stop}
          />
        )}
      </main>
    </div>
  );
}
