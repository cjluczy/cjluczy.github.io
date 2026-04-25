const http = require("http");
const fs = require("fs");
const path = require("path");

loadEnv(path.join(process.cwd(), ".env"));

const PORT = Number(process.env.AI_PORT || 8787);
const API_KEY = process.env.AI_API_KEY || "";
const BASE_URL = (process.env.AI_BASE_URL || "https://api.siliconflow.cn/v1").replace(/\/$/, "");
const MODEL = process.env.AI_MODEL || "Qwen/Qwen3-8B";
const MAX_TOKENS = Number(process.env.AI_MAX_TOKENS || 900);
const TEMPERATURE = Number(process.env.AI_TEMPERATURE || 0.7);
const CORS_ALLOW_ORIGIN = process.env.CORS_ALLOW_ORIGIN || "*";

const server = http.createServer(async (req, res) => {
  setCorsHeaders(res);

  if (req.method === "OPTIONS") {
    res.writeHead(204);
    res.end();
    return;
  }

  if (req.url === "/health" && req.method === "GET") {
    sendJson(res, 200, {
      ok: true,
      provider: "siliconflow-compatible",
      model: MODEL,
      hasApiKey: Boolean(API_KEY)
    });
    return;
  }

  if (req.url === "/api/blog-ai" && req.method === "POST") {
    if (!API_KEY) {
      sendJson(res, 500, {
        error: "Missing AI_API_KEY in .env"
      });
      return;
    }

    try {
      const body = await readJsonBody(req);
      const messages = buildMessages(body);
      const upstream = await fetch(`${BASE_URL}/chat/completions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${API_KEY}`
        },
        body: JSON.stringify({
          model: MODEL,
          messages,
          max_tokens: MAX_TOKENS,
          temperature: TEMPERATURE,
          stream: false
        })
      });

      const text = await upstream.text();
      let payload = {};
      try {
        payload = text ? JSON.parse(text) : {};
      } catch (error) {
        payload = { raw: text };
      }

      if (!upstream.ok) {
        sendJson(res, upstream.status, {
          error: "Upstream AI request failed",
          provider: "siliconflow-compatible",
          details: payload
        });
        return;
      }

      const reply = extractReplyText(payload);
      sendJson(res, 200, {
        reply: reply || "模型没有返回可解析的文本内容。",
        model: payload.model || MODEL,
        traceId: upstream.headers.get("x-siliconcloud-trace-id") || ""
      });
    } catch (error) {
      sendJson(res, 500, {
        error: error.message || "Unknown server error"
      });
    }
    return;
  }

  sendJson(res, 404, { error: "Not found" });
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`[blog-ai-server] listening on http://127.0.0.1:${PORT}`);
  console.log(`[blog-ai-server] provider: ${BASE_URL}`);
  console.log(`[blog-ai-server] model: ${MODEL}`);
});

function setCorsHeaders(res) {
  res.setHeader("Access-Control-Allow-Origin", CORS_ALLOW_ORIGIN);
  res.setHeader("Access-Control-Allow-Methods", "GET,POST,OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type, Authorization");
}

function sendJson(res, statusCode, payload) {
  res.writeHead(statusCode, { "Content-Type": "application/json; charset=utf-8" });
  res.end(JSON.stringify(payload));
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on("data", chunk => {
      chunks.push(chunk);
    });
    req.on("end", () => {
      try {
        const raw = Buffer.concat(chunks).toString("utf8").trim();
        resolve(raw ? JSON.parse(raw) : {});
      } catch (error) {
        reject(new Error("Invalid JSON body"));
      }
    });
    req.on("error", reject);
  });
}

function buildMessages(body) {
  const metadata = body && typeof body.metadata === "object" ? body.metadata : {};
  const history = Array.isArray(body.history) ? body.history : [];
  const context = Array.isArray(body.context) ? body.context : [];
  const message = typeof body.message === "string" ? body.message.trim() : "";

  const systemPrompt =
    metadata.systemPrompt ||
    "你是这个博客的 Live2D AI 助手。回答要简洁、友好，优先结合提供的博客上下文。";

  const messages = [{ role: "system", content: systemPrompt }];

  if (context.length) {
    const contextText = context
      .map((item, index) => {
        const title = item && item.title ? item.title : `文章 ${index + 1}`;
        const url = item && item.url ? item.url : "/";
        const excerpt = item && item.excerpt ? item.excerpt : "";
        return `[#${index + 1}] ${title}\n链接: ${url}\n摘要: ${excerpt}`;
      })
      .join("\n\n");

    messages.push({
      role: "system",
      content:
        "以下是从博客站内检索得到的相关文章，请优先基于这些内容回答；如果信息不足，要明确说是结合现有博客内容做出的有限回答。\n\n" +
        contextText
    });
  }

  history
    .filter(item => item && typeof item.role === "string" && typeof item.content === "string")
    .slice(-8)
    .forEach(item => {
      const role = item.role === "assistant" ? "assistant" : "user";
      messages.push({
        role,
        content: item.content.slice(0, 4000)
      });
    });

  const pageTitle = metadata.title ? `当前页面标题：${metadata.title}\n` : "";
  const pageUrl = metadata.url ? `当前页面链接：${metadata.url}\n` : "";
  messages.push({
    role: "user",
    content: `${pageTitle}${pageUrl}用户问题：${message || "你好"}`
  });

  return messages;
}

function extractReplyText(payload) {
  if (!payload || !Array.isArray(payload.choices) || !payload.choices[0]) {
    return "";
  }

  const choice = payload.choices[0];
  if (choice.message && typeof choice.message.content === "string") {
    return choice.message.content;
  }
  if (typeof choice.text === "string") {
    return choice.text;
  }
  return "";
}

function loadEnv(filePath) {
  if (!fs.existsSync(filePath)) {
    return;
  }

  const content = fs.readFileSync(filePath, "utf8");
  content.split(/\r?\n/).forEach(line => {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) {
      return;
    }

    const index = trimmed.indexOf("=");
    if (index === -1) {
      return;
    }

    const key = trimmed.slice(0, index).trim();
    let value = trimmed.slice(index + 1).trim();
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    if (!process.env[key]) {
      process.env[key] = value;
    }
  });
}
