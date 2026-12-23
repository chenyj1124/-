import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError, getAccessToken, request, setAccessToken } from "./client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("request 401 自动刷新", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    setAccessToken(null);
  });

  it("访问令牌过期后刷新并重试原请求", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ detail: { code: "UNAUTHENTICATED", message: "未认证" } }, 401))
      .mockResolvedValueOnce(jsonResponse({ access_token: "new-token" }))
      .mockResolvedValueOnce(jsonResponse({ id: "c1" }));
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("old-token");

    const result = await request<{ id: string }>("/conversations/c1/messages");

    expect(result).toEqual({ id: "c1" });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[1][0]).toBe("/api/auth/refresh");
    const retryHeaders = fetchMock.mock.calls[2][1].headers as Headers;
    expect(retryHeaders.get("Authorization")).toBe("Bearer new-token");
    expect(getAccessToken()).toBe("new-token");
  });

  it("刷新失败时抛出 401 并清空访问令牌，不循环重试", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ detail: { code: "UNAUTHENTICATED", message: "未认证" } }, 401))
      .mockResolvedValueOnce(jsonResponse({ detail: { code: "UNAUTHENTICATED", message: "未认证" } }, 401));
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("old-token");

    await expect(request("/conversations")).rejects.toBeInstanceOf(ApiRequestError);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(getAccessToken()).toBeNull();
  });

  it("并发 401 只触发一次刷新", async () => {
    let refreshCalls = 0;
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/auth/refresh") {
        refreshCalls += 1;
        await Promise.resolve();
        return jsonResponse({ access_token: "shared-token" });
      }
      const auth = new Headers(init?.headers).get("Authorization");
      if (auth === "Bearer shared-token") {
        return jsonResponse({ ok: url });
      }
      return jsonResponse({ detail: { code: "UNAUTHENTICATED", message: "未认证" } }, 401);
    });
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("stale-token");

    const [a, b] = await Promise.all([request("/a"), request("/b")]);

    expect(a).toEqual({ ok: "/api/a" });
    expect(b).toEqual({ ok: "/api/b" });
    expect(refreshCalls).toBe(1);
  });
});
