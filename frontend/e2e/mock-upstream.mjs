// 可控 Mock 上游：模拟 DeepSeek（OpenAI 兼容）的流式 SSE 响应。
// 供 Playwright 端到端测试使用，不参与生产构建。
import http from "node:http";

const PORT = Number(process.env.MOCK_UPSTREAM_PORT || 9099);

// 分块内容：先 reasoning_content，再 content，最后 [DONE]。
// 通过查询参数 ?mode= 控制行为，方便测试不同场景。
const FLOW = {
  // 普通流式 Markdown 回答
  markdown: {
    reasoning: [],
    content: ["你好，", "我是 **DeepSeek**。\n\n", "下面是一段代码：\n", "```python\nprint('hello')\n```\n", "完成。"],
  },
  // 带深度思考（reasoning_content）
  reasoning: {
    reasoning: ["用户想知道", "深度思考的答案。"],
    content: ["经过思考，", "答案是 **42**。"],
  },
  // 联网搜索场景：仅返回普通内容（搜索来源由后端 mock provider 提供）
  search: {
    reasoning: [],
    content: ["已根据联网", "资料回答。"],
  },
};

function sseLine(obj) {
  return `data: ${JSON.stringify(obj)}\n\n`;
}

function buildStream(mode) {
  const flow = FLOW[mode] || FLOW.markdown;
  const chunks = [];
  const ts = Date.now();
  for (const text of flow.reasoning) {
    chunks.push(sseLine({
      id: `chunk-${ts}`,
      choices: [{ delta: { reasoning_content: text }, index: 0 }],
    }));
  }
  for (const text of flow.content) {
    chunks.push(sseLine({
      id: `chunk-${ts}`,
      choices: [{ delta: { content: text }, index: 0 }],
    }));
  }
  chunks.push("data: [DONE]\n\n");
  return chunks;
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://localhost:${PORT}`);

  if (url.pathname === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ status: "ok" }));
    return;
  }

  if (url.pathname !== "/chat/completions") {
    res.writeHead(404, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "not found" }));
    return;
  }

  // 校验鉴权头，模拟真实上游
  const auth = req.headers.authorization || "";
  if (!auth.startsWith("Bearer mock-key")) {
    res.writeHead(401, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "unauthorized" }));
    return;
  }

  // 读取请求体以决定 mode（客户端把 mode 放进 model 字段）
  let body = "";
  req.on("data", (c) => (body += c));
  req.on("end", () => {
    let mode = "markdown";
    try {
      const parsed = JSON.parse(body || "{}");
      const model = parsed.model || "";
      if (model.includes("reasoner") || model.includes("v4-pro")) mode = "reasoning";
      else if (parsed.messages && parsed.messages.some((m) => m.role === "system")) mode = "search";
    } catch {
      // ignore
    }

    res.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      Connection: "keep-alive",
    });

    const chunks = buildStream(mode);
    let i = 0;
    const timer = setInterval(() => {
      if (i < chunks.length) {
        res.write(chunks[i]);
        i += 1;
      } else {
        clearInterval(timer);
        res.end();
      }
    }, 20);
  });
});

server.listen(PORT, () => {
  // eslint-disable-next-line no-console
  console.log(`mock-upstream listening on http://localhost:${PORT}`);
});
