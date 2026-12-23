import type { User } from "../types";
import { request, setAccessToken } from "./client";

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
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
  return result;
}

export async function logout(): Promise<void> {
  await request<void>("/auth/logout", { method: "POST" });
  setAccessToken(null);
}

export async function restoreSession(): Promise<User | null> {
  try {
    const refreshed = await request<LoginResponse>("/auth/refresh", {
      method: "POST",
    });
    setAccessToken(refreshed.access_token);
    return refreshed.user;
  } catch {
    setAccessToken(null);
    return null;
  }
}

export async function me(): Promise<User> {
  return request<User>("/auth/me");
}
