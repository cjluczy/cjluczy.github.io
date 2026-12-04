#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 日报/周报生成器
模块：GitHub Trending + HackerNews + 金融行情
大模型：硅基流动 (SiliconFlow)
"""

import os
import sys
import json
import urllib.request
import urllib.parse
import datetime
import re

# ---------- 配置 ----------
SILICONFLOW_API_KEY = os.environ.get("SILICONFLOW_API_KEY", "")
SILICONFLOW_BASE = "https://api.siliconflow.cn/v1"
MODEL = os.environ.get("SILICONFLOW_MODEL", "deepseek-ai/DeepSeek-V3")

OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "source/_posts/auto")


# ---------- 通用 HTTP 请求 ----------
def http_get(url, headers=None, timeout=20):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Mozilla/5.0 (compatible; AI-Bot/1.0)")
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


# ---------- 模块 1：GitHub Trending ----------
def fetch_github_trending():
    """抓取 GitHub Trending 页面（不依赖第三方库，简单解析）"""
    try:
        html = http_get("https://github.com/trending?since=daily")
        # 用简单正则提取仓库名
        repos = re.findall(
            r'<h2[^>]*class="[^>]*h3[^>]*>\s*<a href="([^"]+)"', html
        )
        results = []
        for r in repos[:8]:
            full_name = r.strip("/")
            results.append({
                "name": full_name,
                "url": f"https://github.com{ r}",
            })
        return results
    except Exception as e:
        return [{"error": f"GitHub Trending 抓取失败: {e}"}]


# ---------- 模块 2：HackerNews 热门 ----------
def fetch_hackernews(limit=8):
    """用官方 API 抓 HackerNews 热榜"""
    try:
        ids = json.loads(http_get(
            "https://hacker-news.firebaseio.com/v0/topstories.json"
        ))[:limit]
        items = []
        for story_id in ids:
            try:
                item = json.loads(http_get(
                    f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json"
                ))
                items.append({
                    "title": item.get("title", ""),
                    "url": item.get("url", f"https://news.ycombinator.com/item?id={story_id}"),
                    "score": item.get("score", 0),
                    "comments": item.get("descendants", 0),
                })
            except Exception:
                continue
        return items
    except Exception as e:
        return [{"error": f"HackerNews 抓取失败: {e}"}]


# ---------- 模块 3：金融行情 ----------
def fetch_finance():
    """抓主流加密货币行情（CoinGecko 免费 API，无需 Key）"""
    try:
        url = ("https://api.coingecko.com/api/v3/simple/price"
               "?ids=bitcoin,ethereum,solana,binancecoin"
               "&vs_currencies=usd"
               "&include_24hr_change=true"
               "&include_24hr_vol=true")
        data = json.loads(http_get(url))
        mapping = {
            "bitcoin": "BTC",
            "ethereum": "ETH",
            "solana": "SOL",
            "binancecoin": "BNB",
        }
        results = []
        for coin_id, symbol in mapping.items():
            if coin_id in data:
                d = data[coin_id]
                results.append({
                    "symbol": symbol,
                    "price_usd": d.get("usd"),
                    "change_24h": d.get("usd_24h_change"),
                })
        return results
    except Exception as e:
        return [{"error": f"金融数据抓取失败: {e}"}]


# ---------- 大模型调用：硅基流动 ----------
def call_siliconflow(messages, temperature=0.7, max_tokens=4096):
    if not SILICONFLOW_API_KEY:
        raise RuntimeError("SILICONFLOW_API_KEY 未配置")
    payload = {
        "model": MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    req = urllib.request.Request(
        f"{SILICONFLOW_BASE}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {SILICONFLOW_API_KEY}",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    return result["choices"][0]["message"]["content"]


# ---------- 生成文章 ----------
def build_article(report_type="daily"):
    today = datetime.date.today().strftime("%Y-%m-%d")
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. 抓数据
    gh = fetch_github_trending()
    hn = fetch_hackernews()
    fin = fetch_finance()

    raw_data = {
        "date": today,
        "type": report_type,
        "github_trending": gh,
        "hackernews": hn,
        "finance": fin,
    }

    # 2. 交给大模型总结成 Markdown
    title_map = {
        "daily": f"AI 日报 · {today}",
        "weekly": f"AI 周报 · 第 {datetime.date.today().isocalendar()[1]} 周",
    }
    prompt = f"""
你是一位技术博主，擅长写科技日报/周报。请基于以下原始数据，写一篇中文博客文章。

【要求】
1. 标题（Markdown 一级标题）：{title_map[report_type]}
2. 文章分为三大板块：
   - 🚀 GitHub 热门项目精选（挑选 3-5 个，简述亮点）
   - 📰 科技前沿资讯（基于 HackerNews，挑 3-5 条，加上你的点评）
   - 💰 加密货币行情简报（BTC/ETH/SOL/BNB 现价 + 24h 涨跌幅）
3. 结尾加一段「今日观察」，用 100-200 字总结趋势。
4. 语言自然、有观点、不堆砌，适合普通技术读者阅读。
5. 直接输出 Markdown 正文（不要 front-matter，不要 ``` 包裹）。

【原始数据】
{json.dumps(raw_data, ensure_ascii=False, indent=2)}
"""

    content = call_siliconflow(
        messages=[
            {"role": "system", "content": "你是一位资深科技博主，擅长总结信息和写点评。"},
            {"role": "user", "content": prompt},
        ]
    )

    # 3. 组装完整文章（加 front-matter）
    category = "AI日报" if report_type == "daily" else "AI周报"
    slug = f"auto-{report_type}-{today}"
    full_post = f"""---
title: "{title_map[report_type]}"
date: {now_str}
categories:
  - {category}
tags:
  - AI自动生成
  - 科技日报
---

{content.strip()}

---
> 🤖 本文由 AI 自动抓取 + 大模型总结生成，数据源：GitHub Trending / HackerNews / CoinGecko
"""

    # 4. 写入文件
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    filename = f"{slug}.md"
    filepath = os.path.join(OUTPUT_DIR, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(full_post)

    print(f"✅ 生成文章: {filepath}")
    print(f"   标题: {title_map[report_type]}")
    print(f"   字数: {len(full_post)}")
    return filepath


if __name__ == "__main__":
    report_type = sys.argv[1] if len(sys.argv) > 1 else "daily"
    if report_type not in ("daily", "weekly"):
        print("Usage: python ai_blog.py [daily|weekly]")
        sys.exit(1)
    build_article(report_type)
