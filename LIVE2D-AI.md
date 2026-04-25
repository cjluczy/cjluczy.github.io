# Live2D Blog AI

这个博客 AI 已经接入到了 Hexo + Butterfly 主题里，资源入口如下：

- 配置文件：`source/live2d/blog-ai-config.js`
- 前端脚本：`source/live2d/blog-ai.js`
- 样式文件：`source/live2d/blog-ai.css`
- 本地代理：`server/blog-ai-server.js`

## 当前能力

- 右下角会加载 Live2D 看板娘
- 看板娘工具栏新增 `AI` 按钮
- 聊天面板支持站内文章检索
- 如果还没配置后端，会自动退化成“相关文章推荐模式”

## Current modes

- Local preview: prefer the local proxy at `http://127.0.0.1:8787/api/blog-ai`
- Production site: call SiliconFlow directly from the browser

## 现在怎么启动

先启动 AI 代理：

```bash
npm run ai:server
```

再启动博客本地预览：

```bash
npm run server
```

当你本地预览博客时，前端会自动请求：

```text
http://127.0.0.1:8787/api/blog-ai
```

所以你本地打开博客时，Live2D 面板就已经可以真聊天了。

注意：

- 这个本地地址只会在 `localhost` / `127.0.0.1` 下自动启用
- 现在这个仓库已经支持线上页面直接请求 SiliconFlow
- 这意味着 API key 会暴露在浏览器端和网页源码里
- 如果以后你想改成更安全的方式，再把 `apiUrl` 切到你自己的服务端代理即可

## 如何接入真正的大模型后端

本项目已经默认按硅基流动兼容接口配置好了，环境变量文件如下：

- `.env`

当前默认值：

```env
AI_BASE_URL=https://api.siliconflow.cn/v1
AI_MODEL=Qwen/Qwen3-8B
```

如果你后面要换模型，就只改 `.env` 里的 `AI_MODEL`。

前端会向本地代理发一个 `POST` 请求，请求体大致如下：

```json
{
  "message": "用户当前问题",
  "history": [
    { "role": "user", "content": "上一轮提问" },
    { "role": "assistant", "content": "上一轮回答" }
  ],
  "context": [
    {
      "title": "相关文章标题",
      "url": "/2026/04/09/example/",
      "excerpt": "文章摘要"
    }
  ],
  "metadata": {
    "title": "当前页面标题",
    "url": "当前页面地址",
    "systemPrompt": "系统提示词"
  }
}
```

前端支持下面几种返回格式，任意一种都可以：

```json
{ "reply": "回答内容" }
```

```json
{ "answer": "回答内容" }
```

```json
{
  "choices": [
    {
      "message": {
        "content": "回答内容"
      }
    }
  ]
}
```

## 推荐后端方案

因为你这个博客是静态站，API Key 不要直接写进前端。现在的实现就是把 key 放在 `.env`，由本地/服务端代理去请求模型接口。

1. 单独部署一个 FastAPI / Node 后端
2. 后端再去调用 DeepSeek / OpenAI 兼容接口
3. 前端只请求你自己的后端 `apiUrl`

## 重新生成站点

改完前端或代理后执行：

```bash
npm run ai:server
npm run build
```
