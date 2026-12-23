import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, test, vi } from "vitest";

import * as authApi from "../../api/auth";

vi.mock("../../api/auth", () => ({
  register: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
  restoreSession: vi.fn().mockResolvedValue(null),
}));

import AuthPages from "./AuthPages";

function renderLogin() {
  return render(
    <MemoryRouter initialEntries={["/login"]}>
      <AuthPages mode="login" />
    </MemoryRouter>,
  );
}

describe("AuthPages", () => {
  test("shows password mismatch error on register", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/register"]}>
        <AuthPages mode="register" />
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText("用户名"), "alice");
    await user.type(screen.getByLabelText("邮箱"), "alice@example.com");
    await user.type(screen.getByLabelText("密码"), "password123");
    await user.type(screen.getByLabelText("确认密码"), "different123");
    await user.click(screen.getByRole("button", { name: "注册" }));

    expect(await screen.findByText("两次输入的密码不一致")).toBeInTheDocument();
  });

  test("shows login failure message", async () => {
    vi.mocked(authApi.login).mockRejectedValueOnce(
      new Error("邮箱或密码错误"),
    );
    const user = userEvent.setup();
    renderLogin();

    await user.type(screen.getByLabelText("邮箱"), "alice@example.com");
    await user.type(screen.getByLabelText("密码"), "wrong");
    await user.click(screen.getByRole("button", { name: "登录" }));

    expect(await screen.findByText("邮箱或密码错误")).toBeInTheDocument();
  });

  test("calls login with submitted credentials", async () => {
    vi.mocked(authApi.login).mockResolvedValueOnce({
      access_token: "token",
      token_type: "bearer",
      user: { id: 1, username: "alice", email: "alice@example.com" },
    });
    const user = userEvent.setup();
    renderLogin();

    await user.type(screen.getByLabelText("邮箱"), "alice@example.com");
    await user.type(screen.getByLabelText("密码"), "password123");
    await user.click(screen.getByRole("button", { name: "登录" }));

    expect(authApi.login).toHaveBeenCalledWith(
      "alice@example.com",
      "password123",
    );
  });
});
