#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI 多模块博客生成器 v3
- 每天独立生成 4 篇文章：GitHub 篇 / 科技资讯篇 / 金融行情篇 / 股市热点篇
- 输出目录：source/_posts/auto/{module}/auto-{module}-{date}.md
- v3 升级：
  1. 数据源强容错：空数据 / error 直接跳过该模块，不让 LLM 硬编
  2. 多源聚合：每个模块至少 2 个数据源（主+备），内容更充实
  3. 文章内插图：每篇 2-3 张 Unsplash 图自动插入正文
  4. 字数提升：800-1200 字，要求数据对比、具体数字、横向比较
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
# LLM 后端选择：USE_LOCAL_LLM=1 走本地 Ollama，否则走 SiliconFlow
USE_LOCAL_LLM = os.environ.get("USE_LOCAL_LLM", "1") == "1"

# 本地 Ollama
OLLAMA_BASE = os.environ.get("OLLAMA_BASE", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")

# 云端 SiliconFlow（兜底用）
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


def safe_json(text, default=None):
    if default is None:
        default = {}
    if not text:
        return default
    try:
        return json.loads(text)
    except Exception:
        return default


# ---------- 数据有效性校验（核心容错）----------
def is_data_valid(raw_data):
    if raw_data is None:
        return False
    if isinstance(raw_data, (list, str)):
        if not raw_data:
            return False
    if isinstance(raw_data, list) and len(raw_data) == 1:
        item = raw_data[0]
        if isinstance(item, dict) and "error" in item:
            return False
    if isinstance(raw_data, dict):
        # 如果是多源 dict，只要有至少一个数据源有效就算有效
        has_valid = False
        for v in raw_data.values():
            if isinstance(v, list) and v:
                if len(v) == 1 and isinstance(v[0], dict) and "error" in v[0]:
                    continue
                has_valid = True
                break
            elif isinstance(v, dict) and v and "error" not in v:
                has_valid = True
                break
        return has_valid
    return True


# ---------- Unsplash 取图 ----------
def fetch_unsplash_image(query, timeout=15):
    if not UNSPLASH_ACCESS_KEY:
        return None
    try:
        q = urllib.parse.quote(query)
        url = f"https://api.unsplash.com/photos/random?query={q}&orientation=landscape&client_id={UNSPLASH_ACCESS_KEY}"
        data = safe_json(http_get(url, timeout=timeout))
        if data and "urls" in data:
            return data["urls"]["regular"]
    except Exception as e:
        print(f"  [WARN] Unsplash 取图失败: {e}")
    return None


def fetch_cover_image(query):
    u = fetch_unsplash_image(query)
    if u:
        return u, "Unsplash"
    seed = urllib.parse.quote(query.replace(" ", "-"))
    return f"https://picsum.photos/seed/{seed}/1200/600", "Picsum"


# ---------- 模块 1：GitHub Trending + Search API ----------
def fetch_github_trending():
    try:
        html = http_get("https://github.com/trending?since=daily")
        if not html:
            return [{"error": "trending html 空"}]
        repos = re.findall(
            r'<h2[^>]*class="[^>]*h3[^>]*>\s*<a href="([^"]+)"', html
        )
        results = []
        for r in repos[:10]:
            full_name = r.strip("/")
            results.append({"name": full_name, "url": f"https://github.com{r}"})
        return results
    except Exception as e:
        return [{"error": str(e)}]


def fetch_github_search_weekly():
    try:
        since = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
        url = (
            "https://api.github.com/search/repositories"
            f"?q=created:>{since}&sort=stars&order=desc&per_page=10"
        )
        data = safe_json(http_get(url, timeout=15))
        items = data.get("items") or []
        results = []
        for it in items[:10]:
            results.append({
                "name": it.get("full_name", ""),
                "description": it.get("description") or "",
                "stars": it.get("stargazers_count", 0),
                "language": it.get("language") or "",
                "url": it.get("html_url", ""),
            })
        return results
    except Exception as e:
        return [{"error": str(e)}]


# ---------- 模块 2：科技资讯（HN + 36Kr + Solidot）----------
def fetch_hackernews(limit=10):
    try:
        ids = safe_json(http_get(
            "https://hacker-news.firebaseio.com/v0/topstories.json"
        ))[:limit]
        items = []
        for story_id in ids:
            try:
                item = safe_json(http_get(
                    f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json"
                ))
                if not item:
                    continue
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
    try:
        xml_text = http_get("https://36kr.com/feed", timeout=15)
        if not xml_text:
            return [{"error": "36Kr RSS 空"}]
        root = ET.fromstring(xml_text)
        items = []
        for item in root.iter("item"):
            title = item.findtext("title", "")
            link = item.findtext("link", "")
            desc = item.findtext("description", "")
            desc = re.sub(r"<[^>]+>", "", desc)[:200]
            items.append({"title": title, "url": link, "desc": desc})
            if len(items) >= limit:
                break
        return items
    except Exception as e:
        return [{"error": f"36Kr RSS 抓取失败: {e}"}]


def fetch_solidot_rss(limit=8):
    try:
        xml_text = http_get("https://www.solidot.org/index.rss", timeout=15)
        if not xml_text:
            return [{"error": "Solidot RSS 空"}]
        root = ET.fromstring(xml_text)
        items = []
        for item in root.iter("item"):
            title = item.findtext("title", "")
            link = item.findtext("link", "")
            items.append({"title": title, "url": link})
            if len(items) >= limit:
                break
        return items
    except Exception as e:
        return [{"error": f"Solidot RSS 抓取失败: {e}"}]


# ---------- 模块 3：金融行情 ----------
def fetch_crypto():
    try:
        url = ("https://api.coingecko.com/api/v3/simple/price"
               "?ids=bitcoin,ethereum,solana,binancecoin,ripple,dogecoin,cardano,avalanche-2,polkadot,chainlink,polygon-pos,tron"
               "&vs_currencies=usd"
               "&include_24hr_change=true"
               "&include_24hr_vol=true"
               "&include_market_cap=true")
        data = safe_json(http_get(url))
        if not data:
            return [{"error": "coingecko 空"}]
        mapping = {
            "bitcoin": "BTC", "ethereum": "ETH", "solana": "SOL",
            "binancecoin": "BNB", "ripple": "XRP", "dogecoin": "DOGE",
            "cardano": "ADA", "avalanche-2": "AVAX", "polkadot": "DOT",
            "chainlink": "LINK", "polygon-pos": "MATIC", "tron": "TRX",
        }
        results = []
        for cid, sym in mapping.items():
            if cid in data:
                d = data[cid] or {}
                results.append({
                    "symbol": sym,
                    "price_usd": d.get("usd"),
                    "change_24h": round(d.get("usd_24h_change") or 0, 2),
                    "market_cap": d.get("usd_market_cap"),
                    "volume_24h": d.get("usd_24h_vol"),
                })
        return results
    except Exception as e:
        return [{"error": str(e)}]


def fetch_us_stocks():
    """用 Yahoo Finance 免费 API 抓美股行情（海外可访问）"""
    try:
        symbols = ["AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "GOOGL", "META", "NFLX", "AMD", "SPY"]
        results = []
        for s in symbols:
            try:
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval=1d&range=5d"
                data = safe_json(http_get(url, timeout=10))
                result = (data.get("chart") or {}).get("result") or []
                if not result:
                    continue
                r0 = result[0] or {}
                meta = r0.get("meta") or {}
                price = meta.get("regularMarketPrice")
                prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
                if price and prev_close:
                    change_pct = round((price - prev_close) / prev_close * 100, 2)
                else:
                    change_pct = None
                # 抓取近 5 日收盘价，用于计算周涨跌
                timestamps = r0.get("timestamp") or []
                quotes = (r0.get("indicators") or {}).get("quote") or [{}]
                closes = (quotes[0] or {}).get("close") or []
                week_change = None
                if len(closes) >= 2 and closes[0] and price:
                    try:
                        week_change = round((price - closes[0]) / closes[0] * 100, 2)
                    except Exception:
                        pass
                results.append({
                    "symbol": s,
                    "price": round(price, 2) if price else None,
                    "change_pct": change_pct,
                    "week_change_pct": week_change,
                })
            except Exception:
                continue
        return results
    except Exception as e:
        return [{"error": str(e)}]


def fetch_fear_greed():
    try:
        data = safe_json(http_get("https://api.alternative.me/fng/?limit=1", timeout=10))
        arr = (data.get("data") or [{}])[0]
        return {
            "value": arr.get("value", "N/A"),
            "classification": arr.get("value_classification", "N/A"),
        }
    except Exception as e:
        return {"error": str(e)}


# ---------- 模块 4：财经热点（海外稳定 RSS 源）----------
def fetch_bbc_business():
    """BBC Business RSS（海外稳定）"""
    try:
        xml_text = http_get("https://feeds.bbci.co.uk/news/business/rss.xml", timeout=15)
        if not xml_text:
            return [{"error": "BBC Business RSS 空"}]
        root = ET.fromstring(xml_text)
        items = []
        for item in root.iter("item"):
            title = item.findtext("title", "")
            link = item.findtext("link", "")
            desc = item.findtext("description", "")
            desc = re.sub(r"<[^>]+>", "", desc)[:200]
            items.append({"title": title, "url": link, "summary": desc, "source": "BBC Business"})
            if len(items) >= 10:
                break
        return items
    except Exception as e:
        return [{"error": f"BBC Business 抓取失败: {e}"}]


def fetch_reuters_business():
    """Reuters Business RSS（海外稳定）"""
    try:
        xml_text = http_get("https://feeds.reuters.com/reuters/businessNews", timeout=15)
        if not xml_text:
            return [{"error": "Reuters Business RSS 空"}]
        root = ET.fromstring(xml_text)
        items = []
        for item in root.iter("item"):
            title = item.findtext("title", "")
            link = item.findtext("link", "")
            desc = item.findtext("description", "")
            desc = re.sub(r"<[^>]+>", "", desc)[:200]
            items.append({"title": title, "url": link, "summary": desc, "source": "Reuters"})
            if len(items) >= 10:
                break
        return items
    except Exception as e:
        return [{"error": f"Reuters Business 抓取失败: {e}"}]


def fetch_cnbc():
    """CNBC Top News RSS（海外稳定）"""
    try:
        xml_text = http_get("https://www.cnbc.com/id/100003114/device/rss/rss.html", timeout=15)
        if not xml_text:
            return [{"error": "CNBC RSS 空"}]
        root = ET.fromstring(xml_text)
        items = []
        for item in root.iter("item"):
            title = item.findtext("title", "")
            link = item.findtext("link", "")
            desc = item.findtext("description", "")
            desc = re.sub(r"<[^>]+>", "", desc)[:200]
            items.append({"title": title, "url": link, "summary": desc, "source": "CNBC"})
            if len(items) >= 10:
                break
        return items
    except Exception as e:
        return [{"error": f"CNBC 抓取失败: {e}"}]


# ---------- 模块 5：需求雷达（B站 + V2EX + 少数派）----------
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


def fetch_bilibili_trending(limit=15):
    """B站热搜关键词（用浏览器 UA，否则 AI-Bot UA 会被重置连接）"""
    try:
        data = safe_json(http_get(
            f"https://api.bilibili.com/x/web-interface/search/square?limit={limit}",
            headers={"User-Agent": BROWSER_UA},
            timeout=15,
        ))
        if data.get("code") != 0:
            return [{"error": f"B站热搜 code={data.get('code')}"}]
        items = ((data.get("data") or {}).get("trending") or {}).get("list") or []
        results = []
        for it in items[:limit]:
            results.append({
                "keyword": it.get("keyword") or "",
                "heat": it.get("show_name") or it.get("heat") or 0,
                "source": "B站热搜",
            })
        return results
    except Exception as e:
        return [{"error": str(e)}]


def fetch_bilibili_popular(limit=10):
    """B站热门视频（作为热搜的补充，含播放量/评论数）"""
    import time
    last_err = None
    for attempt in range(3):
        try:
            data = safe_json(http_get(
                f"https://api.bilibili.com/x/web-interface/popular?ps={limit}",
                headers={"User-Agent": BROWSER_UA},
                timeout=15,
            ))
            if data.get("code") != 0:
                last_err = f"B站热门 code={data.get('code')}"
                time.sleep(2 * (attempt + 1))
                continue
            items = (data.get("data") or {}).get("list") or []
            if not items:
                last_err = "B站热门返回空列表"
                time.sleep(2 * (attempt + 1))
                continue
            results = []
            for v in items[:limit]:
                stat = v.get("stat") or {}
                results.append({
                    "title": v.get("title") or "",
                    "desc": (v.get("desc") or "")[:200],
                    "play": stat.get("view", 0),
                    "replies": stat.get("reply", 0),
                    "url": f"https://www.bilibili.com/video/{v.get('bvid', '')}",
                    "source": "B站热门视频",
                })
            return results
        except Exception as e:
            last_err = str(e)
            time.sleep(2 * (attempt + 1))
    return [{"error": f"B站热门 3次重试均失败: {last_err}"}]


def fetch_v2ex_hot(limit=10):
    """V2EX 热议话题（开发者吐槽/求助/需求集中地）"""
    try:
        items = safe_json(http_get(
            "https://www.v2ex.com/api/topics/hot.json",
            headers={"User-Agent": BROWSER_UA},
            timeout=15,
        ))
        if not isinstance(items, list):
            return [{"error": f"V2EX 返回非 list: {str(items)[:100]}"}]
        results = []
        for it in items[:limit]:
            node = it.get("node") or {}
            results.append({
                "title": it.get("title") or "",
                "replies": it.get("replies", 0),
                "node": node.get("title") or node.get("name") or "",
                "url": it.get("url") or "",
                "created": it.get("created") or 0,
                "source": "V2EX热议",
            })
        return results
    except Exception as e:
        return [{"error": str(e)}]


def fetch_sspai_hot(limit=10):
    """少数派热榜（工具/效率向，用户对工具有明确付费意愿）"""
    try:
        data = safe_json(http_get(
            "https://sspai.com/api/v1/article/hot/page/get?limit=10&offset=0",
            headers={"User-Agent": BROWSER_UA},
            timeout=15,
        ))
        if data.get("error") != 0:
            return [{"error": f"少数派 error={data.get('error')}"}]
        items = data.get("data") or []
        results = []
        for it in items[:limit]:
            results.append({
                "title": it.get("title") or "",
                "summary": (it.get("summary") or "")[:250],
                "id": it.get("id") or 0,
                "url": f"https://sspai.com/post/{it.get('id', '')}",
                "source": "少数派热榜",
            })
        return results
    except Exception as e:
        return [{"error": str(e)}]


# ---------- 大模型调用 ----------
def call_ollama(messages, temperature=0.4, max_tokens=8000, max_retries=2):
    """调用本地 Ollama（OpenAI 兼容接口）"""
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
        "keep_alive": 0,
        "options": {
            "num_ctx": 16384,
        },
    }
    req = urllib.request.Request(
        f"{OLLAMA_BASE}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    last_err = None
    for attempt in range(max_retries):
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            content = result["choices"][0]["message"]["content"]
            return clean_llm_output(content)
        except Exception as e:
            last_err = e
            wait = 3 * (attempt + 1)
            print(f"  [WARN] Ollama 调用失败 (尝试 {attempt+1}/{max_retries}): {e}")
            import time; time.sleep(wait)
    raise last_err


def call_siliconflow(messages, temperature=0.4, max_tokens=8000, max_retries=3):
    """调用云端 SiliconFlow（兜底用）"""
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
    last_err = None
    for attempt in range(max_retries):
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            content = result["choices"][0]["message"]["content"]
            return clean_llm_output(content)
        except Exception as e:
            last_err = e
            wait = 5 * (attempt + 1)
            print(f"  [WARN] SiliconFlow 调用失败 (尝试 {attempt+1}/{max_retries}): {e}")
            print(f"  [WARN] {wait} 秒后重试...")
            import time; time.sleep(wait)
    raise last_err


def call_llm(messages, temperature=0.4, max_tokens=8000):
    """统一入口：优先本地 Ollama，失败则 fallback 到 SiliconFlow"""
    if USE_LOCAL_LLM:
        try:
            print(f"  [INFO] 使用本地模型: {OLLAMA_MODEL}")
            return call_ollama(messages, temperature, max_tokens)
        except Exception as local_err:
            print(f"  [WARN] 本地模型失败，尝试云端兜底: {local_err}")
    return call_siliconflow(messages, temperature, max_tokens)


# ---------- LLM 输出清洗（兜底：去掉思考过程泄漏）----------
def clean_llm_output(content):
    """如果 LLM 把"思考过程"泄漏到正文里，自动截断到正式标题开始的位置"""
    if not content:
        return content

    # 1. 首先剥离 <think>...</think> 块（DeepSeek 等模型常见的思考泄漏）
    content = re.sub(r'<think>[\s\S]*?</think>', '', content)
    # 有些模型只用 <think> 开头标签，没有闭合
    content = re.sub(r'<think>[\s\S]*$', '', content)

    # 2. 去掉外层 ```markdown ... ``` 代码块包裹（无论是否还有其他内容在前）
    content = content.strip()
    if content.startswith("```"):
        lines = content.split("\n")
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        content = "\n".join(lines).strip()
    # 截断后末尾可能残留 ``` 标记，去掉
    if content.endswith("```"):
        content = content[:-3].strip()

    # 3. 泄漏关键词兜底检测：开头出现这些说明模型在写草稿
    leak_markers = [
        "首先，用户要求", "让我列出", "我需要选", "我需要确保",
        "嗯，用户要求", "用户要求我", "用户给出了", "市场总览部分",
        "我会按市值", "表格需要包含", "最后必须加上", "全文控制在",
        "新闻1:", "新闻1：", "新闻2:", "新闻2：", "新闻3:", "新闻3：",
        "事件背景", "我可以考虑包括", "我没有选",
        "我可以自己想一个标题", "输出格式：", "输出Markdown",
        "确保字数", "语言：中文", "基于输入数据：",
        "现在，写分析时", "现在，选定的新闻",
    ]

    head = content[:500]
    has_leak = any(m in head for m in leak_markers)

    if has_leak:
        # 找到第一个一级标题（# 开头），从那里开始截断
        lines = content.split("\n")
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("# ") and not stripped.startswith("## "):
                content = "\n".join(lines[i:]).strip()
                break

    # 4. 再检查一次代码块残留（可能在截断后暴露出来）
    content = content.strip()
    if content.startswith("```"):
        lines = content.split("\n")
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        content = "\n".join(lines).strip()
    if content.endswith("```"):
        content = content[:-3].strip()

    return content


# ---------- 正文内插图 ----------
def insert_inline_images(content, image_queries):
    paragraphs = [p for p in content.split("\n\n") if p.strip()]
    if len(paragraphs) < 4 or not image_queries:
        return content

    if len(paragraphs) >= 8:
        insert_points = [len(paragraphs) // 3, 2 * len(paragraphs) // 3]
    else:
        insert_points = [len(paragraphs) // 2]

    img_urls = []
    for q in image_queries[:2]:
        u = fetch_unsplash_image(q)
        if u:
            img_urls.append(u)

    if not img_urls:
        return content

    for i, idx in enumerate(sorted(insert_points, reverse=True)):
        if i >= len(img_urls):
            break
        md_img = f"\n\n![插图]({img_urls[i]})\n"
        paragraphs.insert(idx, md_img)

    return "\n\n".join(paragraphs)


# ---------- 生成单篇文章 ----------
def generate_one(module_name, raw_data, title, category, tags, cover_query,
                 inline_queries, system_prompt, user_prompt):
    today = datetime.date.today().strftime("%Y-%m-%d")
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if not is_data_valid(raw_data):
        print(f"  ⚠️  跳过 [{module_name}]：数据源无效/为空，不让 LLM 硬编")
        return None

    print(f"\n=== 生成文章 [{module_name}]: {title} ===")
    cover_url, cover_src = fetch_cover_image(cover_query)
    print(f"  封面图: {cover_url[:60]}... ({cover_src})")

    user_prompt_final = user_prompt.replace(
        "{DATA}", json.dumps(raw_data, ensure_ascii=False, indent=2)
    )

    try:
        content = call_llm([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt_final},
        ])
    except Exception as e:
        print(f"  ⚠️  模块 [{module_name}] LLM 调用失败，跳过该模块: {e}")
        return None

    content = insert_inline_images(content, inline_queries)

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
> 本文由 AI 自动抓取 + 大模型（{MODEL}）总结生成 · 封面图来源：{cover_src}
"""

    out_dir = os.path.join(OUTPUT_DIR, module_name)
    os.makedirs(out_dir, exist_ok=True)
    slug = f"auto-{module_name}-{today}"
    filepath = os.path.join(out_dir, f"{slug}.md")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(full_post)
    print(f"  ✅ 已生成: {filepath}")
    return filepath


# ---------- 主流程 ----------
def build_all():
    # 支持命令行指定只跑某个模块: python ai_blog.py demand
    only_module = sys.argv[1] if len(sys.argv) > 1 else None

    print("\n" + "=" * 60)
    print("🤖 AI 多模块博客生成器 v3")
    print(f"   日期: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if only_module:
        print(f"   仅运行模块: {only_module}")
    print("=" * 60)

    print("\n📡 抓取数据中...")
    gh_trending = fetch_github_trending()
    gh_search = fetch_github_search_weekly()
    hn = fetch_hackernews()
    kr36 = fetch_36kr_rss()
    solidot = fetch_solidot_rss()
    crypto = fetch_crypto()
    stocks = fetch_us_stocks()
    fear_greed = fetch_fear_greed()
    bbc_biz = fetch_bbc_business()
    reuters_biz = fetch_reuters_business()
    cnbc = fetch_cnbc()

    # 模块 5：需求雷达
    bili_trending = fetch_bilibili_trending()
    bili_popular = fetch_bilibili_popular()
    v2ex_hot = fetch_v2ex_hot()
    sspai_hot = fetch_sspai_hot()

    today = datetime.date.today().strftime("%Y-%m-%d")

    generate_one(
        "github",
        {"trending_today": gh_trending, "weekly_top": gh_search},
        f"开源风向 · GitHub 双榜精选 · {today}",
        "开源风向",
        "  - GitHub\n  - 开源热榜\n  - 趋势分析",
        "open source code repository",
        ["programmer laptop code", "github octocat desk"],
        "你是资深开源博主，对生态有清晰判断。",
        """你是开源领域博主。基于以下两个数据源，写一篇中文博客：

【要求】
1. **字数 3500-4000 字**（这是硬指标，必须写满，不要为了凑字数堆废话）
2. **主题聚焦**：先从两个数据源中归纳出 **1-2 个本周核心趋势主题**（例如"AI 基础设施爆发"或"本地运行时回潮"），所有项目点评都围绕这些主题展开，偏离主题的项目一律不写，不要面面俱到罗列所有项目
3. 对比分析：「今日 Trending」vs「近 7 天 star 增速榜」的重合与差异，用 400-500 字分析这两个榜单共同指向的主题是什么
4. **围绕核心主题挑 10-12 个最有代表性的项目**（不是全部项目），每个项目 300-400 字深度点评，必须包含：
   - 项目名称 + 语言 + star 数 + 最近更新频率
   - 核心亮点（技术突破点，不是泛泛而谈）
   - 架构设计或实现思路（1-2 句技术细节）
   - 适用场景（具体到开发者画像和业务场景）
   - 为什么火（市场需求 / 技术趋势 / 社区传播路径）
   - 与同类项目的对比优势和劣势
   - 上手难度和学习曲线评估
5. 结尾「开源风向观察」400-500 字：围绕核心主题给出趋势判断、对国内开发者的启示
6. 有数据、有对比、有观点、有具体技术细节（不要只写"很厉害"这种空话）
7. 直接输出 Markdown 正文

【重要约束】只输出最终文章本身，不要输出任何思考过程、选题决策、新闻评估、计划说明、字数计算。读者看到的应该就是最终文章，不是你的草稿。

【数据】
{DATA}""",
    )

    generate_one(
        "tech",
        {"hackernews": hn, "36kr": kr36, "solidot": solidot},
        f"科技前沿 · 三源资讯精选 · {today}",
        "科技前沿",
        "  - 科技资讯\n  - AI前沿\n  - 国际视野",
        "technology news silicon valley",
        ["robot ai future", "smartphone tech gadget"],
        "你是科技评论博主，跨文化视野。",
        """你是科技评论博主。基于以下三个数据源，写一篇中文博客：

【要求】
1. **字数 3500-4000 字**（这是硬指标，必须写满）
2. **主题聚焦**：先从三个数据源中归纳出 **1-2 个核心主题**（例如"AI Agent 落地"或"芯片竞争"），所有新闻都围绕这些主题展开，偏离主题的新闻一律不写，不要散碎罗列 18 条新闻
3. **围绕核心主题挑 12-15 条最有价值的新闻**，每条 250-350 字深度点评，必须包含：
   - 事件本身（50 字讲清是什么）
   - 技术细节/关键参数（不是泛泛而谈，要给具体数字、版本、规格）
   - 行业影响（对上下游产业链的影响）
   - 对国内开发者/企业的具体意义（可落地的建议）
   - 同类事件的历史对比（如果有）
4. 国内外混合编排：国外（HN）+ 国内（36Kr）+ 中立科技媒体（Solidot）
5. **重点写「AI 相关」和「开发者工具」类新闻**，其他次要新闻可以一笔带过
6. 结尾「今日科技风向」400-500 字：围绕核心主题给出趋势总结、对国内创业者的启示、值得关注的下一个风口
7. 直接输出 Markdown 正文

【重要约束】只输出最终文章本身，不要输出任何思考过程、选题决策、新闻评估、计划说明、字数计算。读者看到的应该就是最终文章，不是你的草稿。

【数据】
{DATA}""",
    )

    generate_one(
        "finance",
        {"crypto": crypto, "us_stocks": stocks, "fear_greed": fear_greed},
        f"金融行情 · 加密货币 & 美股日报 · {today}",
        "金融行情",
        "  - 加密货币\n  - 美股\n  - 市场情绪",
        "finance trading chart stock",
        ["trading chart wall street", "crypto bitcoin coin"],
        "你是资深金融分析师，数据驱动。",
        """你是加密货币/美股分析师。基于以下行情数据，写一篇中文博客：

【要求】
1. **字数 3500-4000 字**（这是硬指标）
2. **主题聚焦**：先从行情数据中归纳出 **1-2 个当日核心市场主线**（例如"AI 板块持续走强"或"避险情绪升温"），所有行情分析都围绕这个主线展开，偏离主线的个别币种/股票一笔带过
3. 开头「市场总览」500-600 字：今天整体是涨还是跌、涨跌幅度、哪些板块领涨领跌、与核心主线的关系
4. **表格 1：加密货币行情**（币种 / 价格 / 24h 涨跌 / 市值 / 24h 成交量），完整列出数据源里的所有 12 个币种
5. **表格 2：美股龙头行情**（代码 / 价格 / 当日涨跌 / 近 5 日涨跌），完整列出数据源里的所有 10 个股票
6. 「核心主线深度分析」600-700 字：
   - 为什么今天是这个主线（宏观数据 / 政策 / 事件驱动）
   - 哪些币种/股票是主线的直接受益者
   - 哪些是间接受益或被错杀
   - 主线能持续多久（判断依据）
7. 「技术分析」400-500 字：
   - 关键支撑位和阻力位（基于当前价格推算）
   - 成交量是否异常放大或萎缩
   - 美股科技板块整体估值处于什么水平（PE 倍数）
   - 哪些股票出现明显的技术形态信号
8. 「市场情绪解读」400-500 字：结合恐慌贪婪指数（Fear & Greed），分析当前市场处于恐慌/贪婪/中性的哪个区间，这个情绪水平与核心主线是否一致
9. 「板块联动分析」400-500 字：加密市场和美股科技股的相关性、资金在不同资产间的轮动迹象、宏观经济数据对两类资产的传导
10. 「风险提示」200-300 字：当前市场最需要警惕的 2-3 个风险点
11. 结尾「明日展望」300-400 字：围绕核心主线给出催化剂、关键价位、操作策略建议
12. **结尾固定加**：⚠️ 免责声明：本文仅为信息整理与观点分享，不构成任何投资建议。投资有风险，入市需谨慎。
13. 直接输出 Markdown 正文

【重要约束】只输出最终文章本身，不要输出任何思考过程、选题决策、新闻评估、计划说明、字数计算。读者看到的应该就是最终文章，不是你的草稿。

【数据】
{DATA}""",
    )

    # Market 篇：BBC → Reuters → CNBC（三级降级，全部海外稳定）
    if is_data_valid(bbc_biz):
        market_data = bbc_biz
        market_data_label = "BBC Business"
    elif is_data_valid(reuters_biz):
        market_data = reuters_biz
        market_data_label = "Reuters Business"
    else:
        market_data = cnbc
        market_data_label = "CNBC(兜底)"
    print(f"\n  ℹ️  Market 篇使用数据源：{market_data_label}")
    generate_one(
        "market",
        {"news": market_data, "source": market_data_label},
        f"市场观察 · 财经热点与投资解读 · {today}",
        "市场观察",
        "  - 财经新闻\n  - 股市解读\n  - 政策风向",
        "stock market economy china",
        ["china stock market shanghai", "business news paper"],
        "你是财经评论员，对 A 股、政策、宏观经济有清晰判断。",
        """你是财经评论员。基于以下财经热点新闻，写一篇中文博客：

【要求】
1. **字数 3500-4000 字**（这是硬指标）
2. **主题聚焦**：先从新闻数据中归纳出 **1-2 个核心主题**（例如"美联储政策转向"或"AI 监管收紧"），所有新闻分析都围绕这些主题展开，偏离主题的新闻一律不写，不要散碎罗列 15 条新闻
3. **围绕核心主题挑 12-15 条最影响市场的真实新闻**（**必须严格基于输入数据，不要编造数据中没有的事件**），每条 250-350 字深度分析：
   - 事件本身（50 字讲清是什么）
   - 涉及的行业/板块
   - 对股市的具体影响（哪些板块受益/承压）
   - 短期和长期的不同影响判断
   - 历史上类似事件的市场反应对比
4. 「热点主题归纳」400-500 字：把核心主题的内在逻辑、驱动因素、连锁反应讲清楚
5. 「投资观察」400-500 字：
   - 当前市场的主线逻辑是什么
   - 哪些板块存在超跌反弹机会
   - 哪些板块需要规避风险
   - 对普通投资者的实操建议（仓位、品种、时机）
6. 「宏观环境解读」200-300 字：当前全球宏观经济环境的关键变量（利率、通胀、汇率）
7. **结尾固定加**：⚠️ 免责声明：本文仅为资讯整理与个人观点，不构成任何投资建议。投资有风险，入市需谨慎。
8. 直接输出 Markdown 正文

【重要约束】只输出最终文章本身，不要输出任何思考过程、选题决策、新闻评估、计划说明、字数计算。读者看到的应该就是最终文章，不是你的草稿。

【数据】
{DATA}""",
    )

    # demand 模块：两段式生成（先骨架后扩写），避免单次长 prompt 质量不稳
    demand_data = {
        "bilibili_trending": bili_trending,
        "bilibili_popular": bili_popular,
        "v2ex_hot": v2ex_hot,
        "sspai_hot": sspai_hot,
    }
    if is_data_valid(demand_data):
        print("\n=== 生成文章 [demand]: 需求雷达（两段式）===")
        try:
            data_str = json.dumps(demand_data, ensure_ascii=False, indent=2)

            # 第一段：结构化初稿（原版）
            draft_prompt = f"""你是资深产品经理，专注于**软件 / AI 赋能方向**的产品机会挖掘。基于以下用户讨论数据，先做一份"结构化初稿"——只输出骨架和每个评估卡片的关键判断点，**不要展开成长文**。

== 筛选标准（关键！）==
**只保留符合以下方向的需求**：
- ✅ 软件工具吐槽/缺失：某个功能不好用、想找替代品、工作流卡点
- ✅ AI 工具使用痛点：模型效果差、付费难、集成难、本地化不足
- ✅ 开发者工具/效率工具需求：自动化脚本、跨平台同步、数据管理
- ✅ 付费意愿明确的场景：用户已经在花钱或明确愿意花钱解决

**必须剔除的需求**：
- ❌ 影视/娱乐评论（"复联5不好看"）
- ❌ 纯人生感慨/情绪吐槽（"害怕成为工人"）
- ❌ 无产品化空间的新闻事件（春晚标识发布、暴雪天气）
- ❌ 硬件/消费品讨论（牙刷、抱枕毯，除非涉及配套软件需求）

如果输入数据中符合"软件/AI"方向的需求不足 3 个，**宁缺毋滥**，少写几个卡片，但不要硬凑。

输入数据：
{data_str}

输出格式（严格按下面结构，每段 50-100 字即可）：

## 今日需求概览
- 主题1：xxx（来源：哪个平台，热度多少——必须用输入数据中的真实数字）
- 主题2：xxx（来源：哪个平台，热度多少——必须用输入数据中的真实数字）

## 今日需求 TOP 榜（只列符合软件/AI方向的）
| 排名 | 需求描述 | 来源平台 | 热度指标 | 产品化方向 |
|---|---|---|---|---|
| 1 | ... | ... | ... | 工具/AI/效率 |
| 2 | ... | ... | ... | ... |
| 3 | ... | ... | ... | ... |

## 需求评估卡片（TOP 3，都是软件/AI方向）

### 需求1：<标题>
- 需求描述：xxx（50 字）
- 紧迫度：X/10，依据：xxx
- 用户画像：xxx
- 付费意愿：xxx
- 竞品现状：xxx
- 技术可行性：xxx
- 建议：⭐/🔍/❌ + 理由

### 需求2：<标题>
（同上 7 项）

### 需求3：<标题>
（同上 7 项）

## 每日趋势总结
- 趋势1：xxx（软件/AI方向）
- 趋势2：xxx

**重要约束**：
- 所有需求点必须严格来自输入数据的真实标题/关键词，不要编造
- 所有热度数字（评论数/播放量）必须直接引用输入数据，不要凭空写"62%用户"这种编造统计
- 如果输入数据中没有某个字段的具体数字，就写"数据不足"，不要编
- **严格按筛选标准剔除无关需求，宁缺毋滥**"""

            draft = call_llm(
                [{"role": "user", "content": draft_prompt}],
                temperature=0.3,
                max_tokens=4000,
            )
            print(f"  初稿完成，字数: {len(draft)}")

            # 第二段：扩写到 3500-4000 字（原版）
            expand_prompt = f"""你是资深产品经理，专注于**软件 / AI 赋能方向**。下面是一份"结构化初稿"，请把它扩写成 **3500-4000 字** 的完整博客文章。

要求：
1. 保留初稿的所有结构（概览/TOP榜/评估卡片/趋势总结）
2. **每个评估卡片的 7 个字段**都要展开：
   - 需求描述：扩写到 100-150 字（具体场景：用户用什么软件、卡在哪一步、想实现什么）
   - 紧迫度评分依据：扩写到 80-100 字（引用真实数据）
   - 用户画像：扩写到 60-80 字（开发者/产品经理/普通办公用户，具体到使用场景）
   - 付费意愿：扩写到 60-80 字（给具体区间：C端 ¥9.9-99/月，B端 ¥5000-5万/年）
   - 竞品现状：扩写到 80-100 字（现有工具的不足，举 1-2 个具体产品名）
   - 技术可行性：扩写到 80-100 字（MVP 人天估算、技术难点、可复用开源组件）
   - 建议：扩写到 60-80 字（具体理由：为什么值得做/为什么放弃）
3. 概览部分扩写到 400-500 字（围绕软件/AI 方向归纳主题）
4. 趋势总结扩写到 400-500 字（对国内软件创业者的 2-3 条具体启示）
5. TOP 榜保留 Markdown 表格格式，"产品化方向"列要写清楚（工具/AI SaaS/效率插件/跨平台方案）
6. **客观咨询报告风格**，不要抒情、不要鸡汤
7. **严格禁止编造数据**：所有百分比、人数、金额、统计都必须来自初稿或输入数据，没有就写"数据不足"或"待调研"
8. **保持软件/AI 方向**：不要在扩写时跑题到影视/娱乐/硬件/消费品
9. 直接输出完整 Markdown 正文，不要解释你的扩写思路

== 初稿 ==
{draft}"""

            demand_content = call_llm(
                [{"role": "user", "content": expand_prompt}],
                temperature=0.4,
                max_tokens=8000,
            )
            print(f"  终稿完成，字数: {len(demand_content)}")

            # 手动写文件（不走 generate_one 的一次性 LLM 调用）
            cover_url, cover_src = fetch_cover_image("radar signal analysis dashboard")
            demand_content = insert_inline_images(demand_content, ["user feedback survey", "product opportunity analysis"])

            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            full_post = f"""---
title: "需求雷达 · 今日用户吐槽与产品机会评估 · {today}"
date: {now_str}
cover: "{cover_url}"
category: "需求雷达"
tags:
  - 需求分析
  - 用户洞察
  - 产品机会
---

{demand_content.strip()}

---
> 本文由 AI 自动抓取 + 大模型（{MODEL}）总结生成 · 封面图来源：{cover_src}
"""
            out_dir = os.path.join(OUTPUT_DIR, "demand")
            os.makedirs(out_dir, exist_ok=True)
            filepath = os.path.join(out_dir, f"auto-demand-{today}.md")
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(full_post)
            print(f"  ✅ 已生成: {filepath}")
        except Exception as e:
            print(f"  ⚠️  demand 模块两段式生成失败: {e}")

    print("\n✅ v3 全部生成完成！")


if __name__ == "__main__":
    build_all()
