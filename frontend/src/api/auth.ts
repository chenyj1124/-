import type { Conversation, User } from "../types";
import { request, setAccessToken } from "./client";

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
  // 后端在该次登录成功后原子创建的全新空白会话。
  conversation?: Conversation | null;
}

export interface PendingLoginConversation {
  id: string | null;
  source: "login" | "refresh";
}

let pendingConversation: PendingLoginConversation | null = null;

// 供 ChatPage 挂载时读取本次登录应默认选中的会话；读取一次即清空，避免重复消费。
export function consumePendingConversation(): PendingLoginConversation | null {
  const current = pendingConversation;
  pendingConversation = null;
  return current;
}

export function clearPendingConversation(): void {
  pendingConversation = null;
}

export async function register(
  username: string,
  email: string,
  password: string,
): Promise<User> {
  return request<User>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ username, email, password }),
  });
}

export async function login(email: string, password: string): Promise<LoginResponse> {
  const result = await request<LoginResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  setAccessToken(result.access_token);
  pendingConversation = {
    id: result.conversation?.id ?? null,
    source: "login",
  };
  return result;
}

export async function logout(): Promise<void> {
  await request<void>("/auth/logout", { method: "POST" });
  setAccessToken(null);
  clearPendingConversation();
}

export async function restoreSession(): Promise<User | null> {
  try {
    const refreshed = await request<LoginResponse>("/auth/refresh", {
      method: "POST",
    });
    setAccessToken(refreshed.access_token);
    // 本次 SPA 流程中若刚完成登录，保留 login 标记，避免被 RequireAuth 的刷新覆盖。
    if (pendingConversation?.source !== "login") {
      pendingConversation = {
        id: refreshed.conversation?.id ?? null,
        source: "refresh",
      };
    }
    return refreshed.user;
  } catch {
    setAccessToken(null);
    clearPendingConversation();
    return null;
  }
}

export async function me(): Promise<User> {
  return request<User>("/auth/me");
}
