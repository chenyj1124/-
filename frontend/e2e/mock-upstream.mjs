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
  // 空结果或搜索失败：明确披露不确定性，不伪造事实
  uncertain: {
    reasoning: [],
    content: ["未检索到可核验的联网来源，", "回答未经外部资料核验，可能过时，请谨慎判断。"],
  },
};

function sseLine(obj) {
  return `data: ${JSON.stringify(obj)}\n\n`;
}

// 模拟遵循 grounding prompt 的模型：仅复述 system prompt 中的检索资料并按编号引用，
// 不编造资料之外的事实。真实生成能力由配置的 DeepSeek 模型提供。
function buildGroundedContent(systemText) {
  const marker = "\n【联网检索资料】\n";
  const start = systemText.lastIndexOf(marker);
  const section =
    start === -1
      ? ""
      : systemText
          .slice(start + marker.length)
          .split("【检索状态提示】")[0] || "";
  const entries = [...section.matchAll(/\[(\d+)\]\s+([^\n]+)\n([^\n]*)/g)].map((m) => ({
    n: m[1],
    title: m[2].trim(),
    snippet: m[3].trim(),
  }));
  if (entries.length === 0) return FLOW.uncertain.content;

  const parts = [`根据联网检索到的 ${entries.length} 条可核验来源：\n\n`];
  for (const e of entries.slice(0, 3)) {
    parts.push(`- ${e.title}：${e.snippet.slice(0, 120)} [${e.n}]\n`);
  }
  parts.push("\n以上结论均来自所列来源，请点击来源链接核验原文。");
  return parts;
}

function buildStream(mode, options = {}) {
  const flow =
    mode === "search"
      ? { reasoning: options.reasoning || [], content: buildGroundedContent(options.systemText) }
      : FLOW[mode] || FLOW.markdown;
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
    let systemText = "";
    let withReasoning = false;
    try {
      const parsed = JSON.parse(body || "{}");
      const model = parsed.model || "";
      systemText = (parsed.messages || [])
        .filter((m) => m.role === "system")
        .map((m) => m.content || "")
        .join("\n");
      withReasoning = model.includes("reasoner") || model.includes("v4-pro");
      if (systemText.includes("检索状态提示")) mode = "uncertain";
      else if (systemText.includes("联网检索资料")) mode = "search";
      else if (withReasoning) mode = "reasoning";
    } catch {
      // ignore
    }

    res.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      Connection: "keep-alive",
    });

    const chunks = buildStream(mode, {
      systemText,
      reasoning: mode === "search" && withReasoning ? FLOW.reasoning.reasoning : [],
    });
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
