import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  BrandMark,
  ChevronDownIcon,
  FolderIcon,
  SparkIcon,
} from "../../components/BrandMark";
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
import { useStreamingChat } from "./useStreamingChat";

function activeStorageKey(userId: number) {
  return `deepseek.activeConversation.${userId}`;
}

function errorText(error: unknown): string {
  return error instanceof Error && error.message
    ? error.message
    : "操作失败，请重试";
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
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [messagesError, setMessagesError] = useState<string | null>(null);
  const [messagesReloadKey, setMessagesReloadKey] = useState(0);
  const [actionError, setActionError] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const onChangeMessages = useCallback((updater: (prev: Message[]) => Message[]) => {
    setMessages(updater);
  }, []);

  const { send, stop, retry, streaming } = useStreamingChat(
    activeId ?? "",
    messages,
    onChangeMessages,
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    Promise.all([me(), listConversations(), listModels()])
      .then(([currentUser, list, modelList]) => {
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
      })
      .catch((error) => {
        if (cancelled) return;
        setLoadError(errorText(error));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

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
      setMessagesError(null);
      return;
    }
    let cancelled = false;
    setMessagesError(null);
    listMessages(activeId)
      .then((history) => {
        if (cancelled) return;
        setMessages(history);
      })
      .catch((error) => {
        if (cancelled) return;
        setMessages([]);
        setMessagesError(errorText(error));
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId, messagesReloadKey]);

  // 切换会话时同步该会话的模型；新建会话保留用户当前模型选择，
  // 避免异步创建完成后覆盖用户刚做的选择。
  function handleSelect(id: string) {
    setActiveId(id);
    const conv = conversations.find((c) => c.id === id);
    if (conv) setSelectedModel(conv.model_id);
  }

  async function handleNew() {
    setActionError(null);
    try {
      const created = await createConversation();
      setConversations((prev) => [created, ...prev]);
      setActiveId(created.id);
      setMessages([]);
    } catch (error) {
      setActionError(errorText(error));
    }
  }

  async function handleRename(id: string, title: string) {
    setActionError(null);
    try {
      const updated = await renameConversation(id, title);
      setConversations((prev) =>
        prev.map((c) => (c.id === id ? updated : c)),
      );
    } catch (error) {
      setActionError(errorText(error));
    }
  }

  async function handleDelete(id: string) {
    setActionError(null);
    try {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (activeId === id) {
        setActiveId(null);
        setMessages([]);
      }
    } catch (error) {
      setActionError(errorText(error));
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
    // 发送后把当前会话移到侧栏顶部，与后端按最近活动排序保持一致
    setConversations((prev) => {
      const current = prev.find((c) => c.id === activeId);
      if (!current) return prev;
      return [current, ...prev.filter((c) => c.id !== activeId)];
    });
    send(content, {
      modelId: selectedModel,
      deepThinking,
      webSearch,
    });
  }

  if (loading) {
    return <div className="loading">加载中…</div>;
  }

  if (loadError) {
    return (
      <div className="loading error-state" role="alert">
        <p>加载失败：{loadError}</p>
        <button className="retry-button" onClick={() => setReloadKey((k) => k + 1)}>
          重试
        </button>
      </div>
    );
  }

  const currentModel = models.find((m) => m.id === selectedModel) ?? null;

  const isWelcome = Boolean(activeId) && messages.length === 0 && !messagesError;

  return (
    <div className={`chat-layout ${sidebarOpen ? "" : "sidebar-collapsed"}`}>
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
          <div className="chat-header-left">
            <button
              type="button"
              className="header-icon-button"
              aria-label={sidebarOpen ? "收起侧栏" : "展开侧栏"}
              title={sidebarOpen ? "收起侧栏" : "展开侧栏"}
              onClick={() => setSidebarOpen((v) => !v)}
            >
              <BrandMark className="header-mark" />
            </button>
            <span className="chat-title">
              {conversations.find((c) => c.id === activeId)?.title ?? "新会话"}
            </span>
          </div>
          <div className="chat-header-actions">
            <span className="chat-user">{user?.username}</span>
            <button className="header-logout" onClick={handleLogout}>退出</button>
          </div>
        </header>

        {actionError && (
          <div className="error-banner" role="alert">
            <span>{actionError}</span>
            <button onClick={() => setActionError(null)}>关闭</button>
          </div>
        )}

        <div className={`chat-body ${isWelcome ? "chat-body-welcome" : ""}`}>
          {isWelcome && (
            <div className="welcome-hero">
              <div className="welcome-brand">
                <BrandMark className="welcome-mark" />
                <h1>探索未至之境</h1>
                <span className="preview-badge">预览版</span>
              </div>
              <div className="welcome-chips">
                <span className="workspace-chip">
                  <FolderIcon className="chip-icon" />
                  默认工作区
                  <ChevronDownIcon className="chip-chevron" />
                </span>
                <button
                  type="button"
                  className={`mode-chip ${deepThinking ? "active" : ""}`}
                  onClick={() => setDeepThinking((v) => !v)}
                >
                  <SparkIcon className="chip-icon" />
                  {deepThinking ? "深度思考模式" : "标准模式"}
                  <ChevronDownIcon className="chip-chevron" />
                </button>
              </div>
            </div>
          )}
          {messagesError ? (
            <div className="error-banner" role="alert">
              <span>消息加载失败：{messagesError}</span>
              <button
                className="retry-button"
                onClick={() => setMessagesReloadKey((k) => k + 1)}
              >
                重试
              </button>
            </div>
          ) : activeId ? (
            <MessageList messages={messages} onRetry={retry} />
          ) : (
            <p className="chat-placeholder">点击左侧「新建会话」开始</p>
          )}
        </div>

        {activeId && (
          <Composer
            streaming={streaming}
            model={currentModel}
            models={models}
            selectedModel={selectedModel}
            deepThinking={deepThinking}
            webSearch={webSearch}
            onDeepThinkingChange={setDeepThinking}
            onWebSearchChange={setWebSearch}
            onModelChange={setSelectedModel}
            onNew={handleNew}
            onSend={handleSend}
            onStop={stop}
          />
        )}
      </main>
    </div>
  );
}
