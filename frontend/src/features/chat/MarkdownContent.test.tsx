import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import MarkdownContent from "./MarkdownContent";

describe("MarkdownContent", () => {
  it("渲染标题", () => {
    render(<MarkdownContent content="# 标题" />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("标题");
  });

  it("渲染 GFM 表格", () => {
    render(
      <MarkdownContent content={"| a | b |\n|---|---|\n| 1 | 2 |"} />,
    );
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument();
  });

  it("渲染列表和代码块", () => {
    render(<MarkdownContent content={"- 项1\n- 项2\n\n```js\nconst x = 1;\n```"} />);
    expect(screen.getByText("项1")).toBeInTheDocument();
    expect(screen.getByText("项2")).toBeInTheDocument();
    expect(screen.getByText("const x = 1;")).toBeInTheDocument();
  });

  it("流式中间态未闭合围栏仍渲染已有内容", () => {
    render(<MarkdownContent content={"```js\nconst x = 1;\n（未闭合）"} />);
    // 未闭合代码块按文本渲染，不崩溃
    expect(screen.getByText(/const x = 1;/)).toBeInTheDocument();
  });

  it("script 和 onerror 不执行（按文本处理）", () => {
    render(
      <MarkdownContent content={'<script>alert(1)</script><img src=x onerror=alert(1)>'} />,
    );
    // 无 script 元素、无 onerror 属性
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
  });

  it("链接带安全 rel 属性", () => {
    render(<MarkdownContent content="[链接](https://example.com)" />);
    const link = screen.getByRole("link", { name: "链接" });
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("javascript: URL 不显示为可点击链接", () => {
    render(<MarkdownContent content="[x](javascript:alert(1))" />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
