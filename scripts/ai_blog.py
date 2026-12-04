#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 多模块博客生成器 v2
- 每天独立生成 4 篇文章：GitHub 篇 / 科技资讯篇 / 金融行情篇 / 股市热点篇
- 数据源：GitHub Trending / HackerNews / 36Kr RSS / CoinGecko / 财经 RSS
- 封面图：Unsplash API（可选，未配置时用 picsum.photos）
- 大模型：硅基流动 DeepSeek-V3
"""

import os
import sys
import json
import urllib.request
import urllib.parse
import datetime
import re
import xml.etree.ElementTree as ET

# ---------- 配置 ----------
SILICONFLOW_API_KEY = os.environ.get("SILICONFLOW_API_KEY", "")
SILICONFLOW_BASE = "https://api.siliconflow.cn/v1"
MODEL = os.environ.get("SILICONFLOW_MODEL", "deepseek-ai/DeepSeek-V3")

UNSPLASH_ACCESS_KEY = os.environ.get("UNSPLASH_ACCESS_KEY", "")

OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "source/_posts/auto")


# ---------- 通用 HTTP ----------
def http_get(url, headers=None, timeout=20):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Mozilla/5.0 (compatible; AI-Bot/1.0)")
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="ignore")
    except Exception as e:
        print(f"  [WARN] http_get 失败: {url[:80]}... - {e}")
        return ""


# ---------- 封面图：Unsplash ----------
def fetch_cover_image(query):
    """
    按关键词搜索 Unsplash 封面图。
    未配置 UNSPLASH_ACCESS_KEY 时，用 picsum.photos 兜底。
    返回 (封面图 URL, 图片来源说明)
    """
    if UNSPLASH_ACCESS_KEY:
        try:
            q = urllib.parse.quote(query)
            url = f"https://api.unsplash.com/photos/random?query={q}&orientation=landscape&client_id={UNSPLASH_ACCESS_KEY}"
            data = json.loads(http_get(url, timeout=15))
            if data and "urls" in data:
                return data["urls"]["regular"], "Unsplash"
        except Exception as e:
            print(f"  [WARN] Unsplash 取图失败: {e}")

    # 兜底：picsum.photos 关键词 seed
    seed = urllib.parse.quote(query.replace(" ", "-"))
    return f"https://picsum.photos/seed/{seed}/1200/600", "Picsum"


# ---------- 模块 1：GitHub Trending ----------
def fetch_github_trending():
    try:
        html = http_get("https://github.com/trending?since=daily")
        repos = re.findall(
            r'<h2[^>]*class="[^>]*h3[^>]*>\s*<a href="([^"]+)"', html
        )
        results = []
        for r in repos[:10]:
            full_name = r.strip("/")
            results.append({
                "name": full_name,
                "url": f"https://github.com{r}",
            })
        return results
    except Exception as e:
        return [{"error": str(e)}]


# ---------- 模块 2：科技资讯（HackerNews + 36Kr RSS）----------
def fetch_hackernews(limit=10):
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
                })
            except Exception:
                continue
        return items
    except Exception as e:
        return [{"error": str(e)}]


def fetch_36kr_rss(limit=10):
    """36Kr 最新资讯 RSS"""
    try:
        xml_text = http_get("https://36kr.com/feed", timeout=15)
        if not xml_text:
            return [{"error": "RSS 空"}]
        root = ET.fromstring(xml_text)
        items = []
        for item in root.iter("item"):
            title = item.findtext("title", "")
            link = item.findtext("link", "")
            desc = item.findtext("description", "")
            # 简单清洗 HTML
            desc = re.sub(r"<[^>]+>", "", desc)[:200]
            items.append({"title": title, "url": link, "desc": desc})
            if len(items) >= limit:
                break
        return items
    except Exception as e:
        return [{"error": f"36Kr RSS 抓取失败: {e}"}]


# ---------- 模块 3：金融行情（加密货币 + 美股）----------
def fetch_crypto():
    try:
        url = ("https://api.coingecko.com/api/v3/simple/price"
               "?ids=bitcoin,ethereum,solana,binancecoin,ripple,dogecoin"
               "&vs_currencies=usd"
               "&include_24hr_change=true"
               "&include_24hr_vol=true"
               "&include_market_cap=true")
        data = json.loads(http_get(url))
        mapping = {
            "bitcoin": "BTC",
            "ethereum": "ETH",
            "solana": "SOL",
            "binancecoin": "BNB",
            "ripple": "XRP",
            "dogecoin": "DOGE",
        }
        results = []
        for cid, sym in mapping.items():
            if cid in data:
                d = data[cid]
                results.append({
                    "symbol": sym,
                    "price_usd": d.get("usd"),
                    "change_24h": round(d.get("usd_24h_change", 0), 2),
                    "market_cap": d.get("usd_market_cap"),
                })
        return results
    except Exception as e:
        return [{"error": str(e)}]


def fetch_us_stocks():
    """用 Stooq 免费 API 抓美股行情"""
    try:
        symbols = ["aapl.us", "msft.us", "nvda.us", "tsla.us", "spx.us", "inx.us"]
        results = []
        for s in symbols:
            try:
                url = f"https://stooq.com/q/l/?s={s}&f=sd2t2ohlcv&h&e=csv"
                csv = http_get(url, timeout=10)
                if csv:
                    lines = csv.strip().split("\n")
                    if len(lines) >= 2:
                        fields = lines[1].split(",")
                        if len(fields) >= 7:
                            results.append({
                                "symbol": fields[0],
                                "price": fields[6],
                                "date": fields[1],
                            })
            except Exception:
                continue
        return results
    except Exception as e:
        return [{"error": str(e)}]


# ---------- 模块 4：财经热点新闻（东方财富 / 财联社 RSS）----------
def fetch_finance_news():
    """抓取东方财富资讯"""
    try:
        # 东方财富 7x24 快讯 API
        url = "https://np-listapi.eastmoney.com/comm/web/getNewsByColumns?client=web&biz=web_news_col&column=350&order=1&needInteractData=0&page_index=1&page_size=15"
        data = json.loads(http_get(url, timeout=15))
        items = []
        for news in data.get("data", {}).get("list", [])[:10]:
            items.append({
                "title": news.get("title", ""),
                "url": news.get("url_w", news.get("url", "")),
                "summary": news.get("summary", "")[:200],
                "time": news.get("showtime", ""),
            })
        return items
    except Exception as e:
        return [{"error": f"财经新闻抓取失败: {e}"}]


# ---------- 大模型调用 ----------
def call_siliconflow(messages, temperature=0.7, max_tokens=3000):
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


# ---------- 生成单篇文章 ----------
def generate_one(post_type, raw_data, title, category, tags, cover_query):
    today = datetime.date.today().strftime("%Y-%m-%d")
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    print(f"\n=== 生成文章: {title} ===")
    cover_url, cover_src = fetch_cover_image(cover_query)
    print(f"  封面图: {cover_url[:60]}... ({cover_src})")

    # 按类型构造 prompt
    prompts = {
        "github": f"""
你是开源领域博主。基于以下 GitHub Trending 数据，写一篇中文博客：

【要求】
1. 挑选 5-6 个有代表性的项目，每个 100-150 字点评（亮点 / 适用场景 / 为什么火）
2. 最后加一段「开源风向观察」100-200 字
3. 语气轻松、有梗、不堆砌
4. 直接输出 Markdown 正文（不要 front-matter，不要代码块包裹）

【数据】
{json.dumps(raw_data, ensure_ascii=False, indent=2)}
""",
        "tech": f"""
你是科技评论博主。基于以下国内外科技资讯，写一篇中文博客：

【要求】
1. 挑选 6-8 条最有价值的新闻，每条 80-120 字点评（讲清事件 + 影响）
2. 国内（36Kr）和国外（HackerNews）混合编排
3. 结尾「今日科技风向」150 字
4. 观点明确、语言自然
5. 直接输出 Markdown 正文（不要 front-matter）

【数据】
{json.dumps(raw_data, ensure_ascii=False, indent=2)}
""",
        "finance": f"""
你是加密货币/美股分析师。基于以下行情数据，写一篇中文博客：

【要求】
1. 开头给「市场总览」一段话，说清今天整体是涨还是跌
2. 分两个表格：加密货币行情表 + 美股行情表
3. 每个表格后面加一段「行情点评」200 字
4. 结尾给「明日展望」100 字
5. **结尾固定加**：⚠️ 免责声明：本文仅为信息整理与观点分享，不构成任何投资建议。投资有风险，入市需谨慎。
6. 直接输出 Markdown 正文

【数据】
{json.dumps(raw_data, ensure_ascii=False, indent=2)}
""",
        "market": f"""
你是财经评论员。基于以下财经热点新闻，写一篇中文博客：

【要求】
1. 挑 5-8 条最影响市场的新闻
2. 每条分析：事件 + 对股市/行业的潜在影响
3. 结尾「热点点评 + 投资观察」200-300 字，可包含对大盘/板块的看法
4. **结尾固定加**：⚠️ 免责声明：本文仅为资讯整理与个人观点，不构成任何投资建议。投资有风险，入市需谨慎。
5. 直接输出 Markdown 正文

【数据】
{json.dumps(raw_data, ensure_ascii=False, indent=2)}
""",
    }

    content = call_siliconflow([
        {"role": "system", "content": "你是一位资深博主，擅长总结信息和有观点的点评。"},
        {"role": "user", "content": prompts[post_type]},
    ])

    full_post = f"""---
title: "{title}"
date: {now_str}
cover: "{cover_url}"
category: "{category}"
tags:
{tags}
---

{content.strip()}

---
> 🤖 本文由 AI 自动抓取 + 大模型（{MODEL}）总结生成 · 封面图来源：{cover_src}
"""

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    slug = f"auto-{post_type}-{today}"
    filepath = os.path.join(OUTPUT_DIR, f"{slug}.md")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(full_post)
    print(f"  ✅ 已生成: {filepath}")
    return filepath


# ---------- 主流程：一次生成 4 篇 ----------
def build_all():
    print("\n" + "=" * 50)
    print("🤖 AI 多模块博客生成器 v2")
    print(f"   日期: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 50)

    # 1. 抓数据
    print("\n📡 抓取数据中...")
    gh = fetch_github_trending()
    hn = fetch_hackernews()
    kr36 = fetch_36kr_rss()
    crypto = fetch_crypto()
    stocks = fetch_us_stocks()
    finance_news = fetch_finance_news()

    today = datetime.date.today().strftime("%Y-%m-%d")

    # 2. 生成 4 篇
    generate_one(
        "github", gh,
        f"开源风向 · GitHub 今日热榜 · {today}",
        "开源风向",
        "  - GitHub\n  - 开源热榜",
        "open source code programming"
    )

    generate_one(
        "tech",
        {"hackernews": hn, "36kr": kr36},
        f"科技前沿 · 国内外资讯精选 · {today}",
        "科技前沿",
        "  - 科技资讯\n  - AI前沿",
        "technology news innovation"
    )

    generate_one(
        "finance",
        {"crypto": crypto, "us_stocks": stocks},
        f"金融行情 · 加密货币 & 美股日报 · {today}",
        "金融行情",
        "  - 加密货币\n  - 美股",
        "finance trading chart"
    )

    generate_one(
        "market",
        {"finance_news": finance_news},
        f"市场观察 · 财经热点与投资解读 · {today}",
        "市场观察",
        "  - 财经新闻\n  - 股市解读",
        "stock market economy"
    )

    print("\n✅ 全部 4 篇生成完成！")


if __name__ == "__main__":
    build_all()
