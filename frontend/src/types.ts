export interface User {
  id: number;
  username: string;
  email: string;
}

export interface Conversation {
  id: string;
  title: string;
  model_id: string;
  created_at: string;
  updated_at: string;
  last_message_at: string | null;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  reasoning_content: string | null;
  model_id: string | null;
  status: "streaming" | "completed" | "stopped" | "failed";
  sources: Source[] | null;
  search_status?: string | null;
  search_notice?: string | null;
  error_code: string | null;
  created_at: string;
}

export interface Source {
  title: string;
  url: string;
  snippet: string;
}

export interface ModelInfo {
  id: string;
  display_name: string;
  supports_reasoning: boolean;
  upstream_id: string;
  available: boolean;
}

export interface ApiError {
  code: string;
  message: string;
}

export interface ChatRequest {
  content: string;
  model_id: string;
  deep_thinking: boolean;
  web_search: boolean;
}

export type ChatStreamEvent =
  | { type: "ready"; conversation_id: string; user_message_id: string; assistant_message_id: string; model_id: string }
  | { type: "search_started" }
  | { type: "search_result"; sources: Source[]; status?: string; notice?: string }
  | { type: "search_failed"; code: string; message: string; notice: string }
  | { type: "reasoning_delta"; delta: string }
  | { type: "content_delta"; delta: string }
  | { type: "done"; message_id: string }
  | { type: "error"; code: string; message: string; retryable: boolean }
  | { type: "protocol_error"; code: string; message: string };
