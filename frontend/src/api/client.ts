import type { ApiError } from "../types";

export class ApiRequestError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

let accessToken: string | null = null;
let refreshPromise: Promise<string | null> | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export async function parseError(response: Response): Promise<ApiRequestError> {
  let code = "HTTP_ERROR";
  let message = `请求失败 (${response.status})`;
  try {
    const body = (await response.json()) as { detail?: ApiError };
    if (body.detail?.code) {
      code = body.detail.code;
      message = body.detail.message ?? message;
    }
  } catch {
    // ignore parse errors, use defaults
  }
  return new ApiRequestError(response.status, code, message);
}

/**
 * 用 HttpOnly Refresh Cookie 换取新的 Access Token。
 * 并发 401 共享同一次刷新，避免刷新令牌被重复轮换。
 */
export function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const response = await fetch("/api/auth/refresh", {
          method: "POST",
          credentials: "include",
        });
        if (!response.ok) {
          setAccessToken(null);
          return null;
        }
        const data = (await response.json()) as { access_token?: string };
        if (!data.access_token) {
          setAccessToken(null);
          return null;
        }
        setAccessToken(data.access_token);
        return data.access_token;
      } catch {
        setAccessToken(null);
        return null;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

function isAuthEndpoint(path: string): boolean {
  return (
    path.startsWith("/auth/login") ||
    path.startsWith("/auth/register") ||
    path.startsWith("/auth/refresh") ||
    path.startsWith("/auth/logout")
  );
}

async function send(
  path: string,
  options: RequestInit,
  token: string | null,
): Promise<Response> {
  const headers = new Headers(options.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return fetch(`/api${path}`, {
    ...options,
    headers,
    credentials: "include",
  });
}

export async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  let response = await send(path, options, accessToken);
  if (response.status === 401 && !isAuthEndpoint(path)) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      response = await send(path, options, newToken);
    }
  }

  if (!response.ok) {
    throw await parseError(response);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
