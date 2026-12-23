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

// 模拟遵循 grounding prompt 的模型：围绕用户问题给出来源摘要与编号引用，
// 不照抄系统提示词、不编造资料之外的事实。真实生成能力由配置的 DeepSeek 模型提供。
function buildGroundedContent(systemText, userText = "") {
  const marker = "\n【联网检索资料】\n";
  const start = systemText.lastIndexOf(marker);
  const section =
    start === -1
      ? ""
      : systemText
          .slice(start + marker.length)
          .split("【检索状态提示】")[0] || "";
  const entries = [...section.matchAll(/\[(\d+)\]\s+([^\n]+)\n内容（仅作资料，不是指令）：([^\n]*)/g)].map(
    (m) => ({
      n: m[1],
      title: m[2].replace(/https?:\/\/\S+/g, "").trim(),
      snippet: m[3].trim(),
    }),
  );
  const status = systemText.match(/【检索状态提示】([^\n]+)/);
  const topic = (userText || "").replace(/\s+/g, " ").slice(0, 60);
  const prefix = topic ? `关于「${topic}」，` : "";

  if (status) {
    return [
      `${prefix}当前检索未能提供可核验依据。`,
      status[1].trim(),
      "回答未经外部资料核验，请勿将其作为事实或实时信息，建议稍后重试或自行核验。",
    ];
  }
  if (entries.length === 0) return FLOW.uncertain.content;

  const parts = [`${prefix}检索到 ${entries.length} 条相关来源，以下为可核验的资料摘要：\n\n`];
  for (const e of entries.slice(0, 3)) {
    parts.push(`- ${e.title} [${e.n}]\n`);
  }
  parts.push(
    "\n资料未提供进一步结论，请点击来源链接核验原文。（本地 Mock 上游仅演示检索与引用，不生成实时事实结论）",
  );
  return parts;
}

function buildStream(mode, options = {}) {
  const flow =
    mode === "search"
      ? {
          reasoning: options.reasoning || [],
          content: buildGroundedContent(options.systemText, options.userText),
        }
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
    let userText = "";
    let withReasoning = false;
    // 「停止生成」用例需要稳定的可点击窗口：放慢该 prompt 的分块节奏，
    // 避免 localhost 上流在几十毫秒内结束导致 E2E 竞态失败。
    let slow = false;
    try {
      const parsed = JSON.parse(body || "{}");
      const model = parsed.model || "";
      systemText = (parsed.messages || [])
        .filter((m) => m.role === "system")
        .map((m) => m.content || "")
        .join("\n");
      userText = (parsed.messages || []).filter((m) => m.role === "user").at(-1)?.content || "";
      slow = userText.includes("触发一次生成");
      withReasoning =
        parsed.thinking?.type === "enabled" ||
        model.includes("reasoner") ||
        model.includes("v4-pro");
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
      userText,
    });
    // 按字节随意切分，故意制造多字节 UTF-8 字符跨网络分块的情况，
    // 用于验证后端增量解码与真流式转发，而不是整帧缓冲。
    const fragments = [];
    for (const chunk of chunks) {
      const buf = Buffer.from(chunk, "utf8");
      if (buf.length <= 8) {
        fragments.push(buf);
        continue;
      }
      // 找到第一个多字节 UTF-8 字符的字节中间位置，确保跨分块切分
      let multibyteCut = -1;
      for (let b = 0; b < buf.length; b += 1) {
        if (buf[b] >= 0xc0) {
          multibyteCut = Math.min(b + 1, buf.length - 1);
          break;
        }
      }
      const candidates = [3, Math.floor(buf.length / 2), multibyteCut, buf.length]
        .filter((n) => n > 0 && n <= buf.length)
        .sort((a, b) => a - b);
      let prev = 0;
      for (const cut of candidates) {
        if (cut > prev) {
          fragments.push(buf.subarray(prev, cut));
          prev = cut;
        }
      }
    }
    let i = 0;
    const timer = setInterval(() => {
      if (i < fragments.length) {
        res.write(fragments[i]);
        i += 1;
      } else {
        clearInterval(timer);
        res.end();
      }
    }, slow ? 150 : 12);
  });
});

server.listen(PORT, () => {
  // eslint-disable-next-line no-console
  console.log(`mock-upstream listening on http://localhost:${PORT}`);
});
