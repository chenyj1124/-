import type { Conversation, Message } from "../types";
import { request } from "./client";

export async function listConversations(): Promise<Conversation[]> {
  return request<Conversation[]>("/conversations");
}

export async function createConversation(): Promise<Conversation> {
  return request<Conversation>("/conversations", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export async function renameConversation(
  id: string,
  title: string,
): Promise<Conversation> {
  return request<Conversation>(`/conversations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export async function deleteConversation(id: string): Promise<void> {
  await request<void>(`/conversations/${id}`, { method: "DELETE" });
}

export async function listMessages(conversationId: string): Promise<Message[]> {
  return request<Message[]>(`/conversations/${conversationId}/messages`);
}
