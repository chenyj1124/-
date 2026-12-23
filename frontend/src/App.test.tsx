import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";

vi.mock("./api/auth", () => ({
  restoreSession: vi.fn().mockResolvedValue(null),
  login: vi.fn(),
  register: vi.fn(),
  logout: vi.fn(),
}));

import App from "./App";

test("renders the login route", async () => {
  window.history.pushState({}, "", "/login");
  render(<App />);

  expect(
    await screen.findByRole("heading", { name: "登录 DeepSeek" }),
  ).toBeInTheDocument();
});
