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
  name: string;
  supports_reasoning: boolean;
  available: boolean;
}

export interface ApiError {
  code: string;
  message: string;
}
