"""新浪财经汇率新闻爬虫

选型说明（与项目技术栈适配）：
- 主路径：crawlee（Python，>=1.0，`BeautifulSoupCrawler`）。复用其内置能力——
  请求队列、自动重试（max_request_retries）、请求超时（request_handler_timeout）、
  并发控制、失败回调与日志，满足"抓取失败/异常"的统一处理，无需自行实现调度。
- 兜底路径：requests + beautifulsoup4（项目已有依赖）。当 crawlee 未安装、版本不兼容
  或运行异常时自动接管，保证线上始终可抓，不影响主业务流程。

新闻源：
1) 新浪财经外汇频道页面 https://finance.sina.com.cn/forex/ （HTML，crawlee 抓取）
2) 新浪财经滚动新闻 JSON API（feed.mix.sina.com.cn）作为补充，字段更完整

来源（source）字段的取值约定：
- 以文章详情页自身标注为准：优先取 <span class="source">（新浪财经正文页标题下方的
  date-source 区块），例如「环球市场播报」；
- 该字段缺失时，退回正文内容里的标注/提及（「文章来源：XXX」「（来源：XXX）」
  「据路透社报道」）；
- 列表页、侧边栏、meta 标签、列表接口字段（如 media_name）一律不参与，也不作为兜底；
- 详情页与正文都没有 → 保留空字符串，由调用方按「来源缺失」处理。
"""
import re
import time
import hashlib
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

import requests
from bs4 import BeautifulSoup

from .. import config
from . import signals

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Referer": "https://finance.sina.com.cn"}
FOREX_PAGE = "https://finance.sina.com.cn/forex/"
ROLL_API = "https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid=2516&num=50&page=1"

_health: dict = {}


def _track(name: str, ok: bool, ms: float, err: str = ""):
    h = _health.setdefault(name, {"success": 0, "fail": 0, "calls": 0,
                                  "last": "", "last_status": "", "last_error": ""})
    h["calls"] += 1
    h["success" if ok else "fail"] += 1
    h["last"] = dt.datetime.now().isoformat(timespec="seconds")
    h["last_status"] = "ok" if ok else "fail"
    if not ok and err:
        h["last_error"] = err[:200]


def health_report() -> dict:
    out = {}
    for k, v in _health.items():
        if not v.get("calls"):
            continue
        total = v["calls"]
        out[k] = {**v, "avail": round(v["success"] / total * 100, 1) if total else 0.0}
    return out


def _news_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


# ---------- 正文来源解析（唯一来源：文章正文页） ----------
# 优先取详情页文章元信息里的来源位 <span class="source">（新浪：标题下方的
# <div class="date-source"><span class="date">…</span><span class="source">…</span>）；
# 没有该字段时再退回正文内的显式标注（文章来源：X / 本文来源：X / 来源：X / 转载自 X）
# 与提及式表述（据路透社报道）。列表页、侧边栏、外部接口字段一律不参与，缺失即留空。
# 新浪详情页的来源位既可能是 <span class="source">，也可能是
# <a class="source ent-source">第一财经</a>，所以按 class 选择而不是按标签
_SOURCE_SELECTORS = ("div.date-source .source", "div.date-source .ent-source",
                     ".article-info .source", ".article-header .source",
                     ".source.ent-source", "span.source", "a.source", ".ent-source")
_BODY_SELECTORS = ("#artibody", "#article_content", "#articleContent",
                   "div.article", "div.article-content", "div.art_content", "article")
# "来源"前面若是这些词，说明标的是资料/图表出处，不是文章出处
_SRC_EXCLUDED_PREFIX = ("资料", "数据", "图片", "图表", "制图", "封面", "视觉", "视频", "音频")
# 图表说明里的"来源"同样不算文章出处
_SRC_CHART_CONTEXT = ("日线图", "周线图", "月线图", "走势图", "制图", "图表", "K线图", "示意图")
# 无信息量的兜底词，视为未标注
_SRC_GENERIC = {"网络", "互联网", "媒体", "综合", "未知", "不详", "本站", "本网",
                "转载", "报道", "消息", "外媒", "相关", "上述", "该报", "该社"}

_VALUE = r"([^\s，,。；;、|｜/（）()【】\[\]<>“”\"']{2,24})"
_RE_SRC_STRONG = re.compile(r"(?:文章来源|本文来源|文章出处|内容来源|信息来源|稿源)\s*[：:]\s*" + _VALUE)
_RE_SRC_REPOST = re.compile(r"(?:转载自|转自|来源于)\s*[：:]?\s*" + _VALUE)
_RE_SRC_PLAIN = re.compile(r"来源\s*[：:]\s*" + _VALUE)
_RE_SRC_MENTION = re.compile(r"据\s*([^\s，,。；;、：:“”\"'（）()]{2,12}?)\s*(?:报道|消息|透露)")

_source_cache: dict[str, str] = {}


def _clean_source(value: str) -> str:
    v = (value or "").strip().strip("：:，,。.；;、|｜/·\"'“”‘’（）()【】[]")
    # <span class="source">来源：xxx</span> 这类带前缀的写法，去掉标签词
    v = re.sub(r"^(?:文章|本文|内容|信息)?(?:来源|出处|稿源)\s*[：:]\s*", "", v).strip()
    v = re.split(r"(?:记者|编辑|责任编辑|特约|实习生|摄)", v)[0].strip()
    if not 2 <= len(v) <= 24:
        return ""
    if v in _SRC_GENERIC or v.isdigit():
        return ""
    if not re.search(r"[\u4e00-\u9fa5A-Za-z]", v):
        return ""
    return v


def _article_body_text(soup: BeautifulSoup) -> str:
    """取出正文容器内的纯文本；找不到正文容器返回空串。"""
    node = None
    for sel in _BODY_SELECTORS:
        cand = soup.select_one(sel)
        if cand is not None and len(cand.get_text(strip=True)) >= 40:
            node = cand
            break
    if node is None:
        return ""
    for junk in node.select("script, style, .article-editor, .appendQr_wrap, .img_wrapper"):
        junk.decompose()
    return node.get_text("\n", strip=True)


def _extract_source_from_html(html: str) -> str:
    """详情页来源解析：先取 span.source，再退回正文标注/提及，都没有返回空串。"""
    soup = BeautifulSoup(html, "html.parser")
    for sel in _SOURCE_SELECTORS:
        el = soup.select_one(sel)
        if el is None:
            continue
        v = _clean_source(el.get_text(" ", strip=True))
        if v:
            return v
    return _extract_source_from_text(_article_body_text(soup))


def _extract_source_from_text(text: str) -> str:
    """从正文文本里提取来源；未标注返回空串（不做任何跨位置兜底）。"""
    if not text:
        return ""
    for pattern in (_RE_SRC_STRONG, _RE_SRC_REPOST, _RE_SRC_PLAIN):
        for m in pattern.finditer(text):
            if pattern is _RE_SRC_PLAIN:
                before2 = text[max(0, m.start() - 2):m.start()]
                if any(before2.endswith(p) for p in _SRC_EXCLUDED_PREFIX):
                    continue
                near = text[max(0, m.start() - 30):m.start()]
                if any(w in near for w in _SRC_CHART_CONTEXT):
                    continue
            v = _clean_source(m.group(1))
            if v:
                return v
    for m in _RE_SRC_MENTION.finditer(text):
        v = _clean_source(m.group(1))
        if v:
            return v
    return ""


def _decode_html(resp) -> str:
    """按 utf-8 → chardet 猜测 → gb18030 顺序解码。
    新浪页面以 utf-8 为主，而 apparent_encoding 偶有误判（会解成乱码，导致来源丢失）。"""
    raw = resp.content
    for enc in ("utf-8", resp.apparent_encoding, "gb18030"):
        if not enc:
            continue
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def _fetch_article_source(url: str) -> str:
    """抓正文页并解析来源；网络/解析失败返回空串（不缓存失败，下次重试）。"""
    if not url:
        return ""
    if url in _source_cache:
        return _source_cache[url]
    t0 = time.time()
    try:
        r = requests.get(url, headers=HEADERS, timeout=config.NEWS_DETAIL_TIMEOUT)
        r.raise_for_status()
        src = _extract_source_from_html(_decode_html(r))
    except Exception as e:
        _track("source_detail", False, (time.time() - t0) * 1000, f"{type(e).__name__}: {e}")
        return ""
    _track("source_detail", True, (time.time() - t0) * 1000)
    if len(_source_cache) > 800:
        _source_cache.clear()
    _source_cache[url] = src
    return src


def _fill_sources(items: list[dict]) -> None:
    """并发补齐来源字段（仅正文来源；缺失写空串）。"""
    if not items:
        return
    workers = max(1, min(config.NEWS_DETAIL_WORKERS, len(items)))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="fx-src") as pool:
        for it, src in zip(items, pool.map(lambda x: _fetch_article_source(x["url"]), items)):
            it["source"] = src


def _parse_links(html: str) -> list[dict]:
    """从新浪外汇频道页面提取新闻条目（标题 / 链接 / 时间）。"""
    soup = BeautifulSoup(html, "html.parser")
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href.startswith("http"):
            continue
        if "finance.sina.com" not in href or not (".shtml" in href or ".d.html" in href):
            continue
        if href in seen:
            continue
        title = a.get_text(" ", strip=True)
        if len(title) < 8:
            continue
        # 时间：紧跟的 <span> 里的 HH:MM
        time_text = None
        sib = a.find_next_sibling("span")
        if sib:
            t = sib.get_text(strip=True)
            if re.match(r"^\d{1,2}:\d{2}$", t):
                time_text = t
        if time_text is None:
            parent = a.parent
            if parent is not None:
                sp = parent.find("span")
                if sp:
                    t = sp.get_text(strip=True)
                    if re.match(r"^\d{1,2}:\d{2}$", t):
                        time_text = t
        seen.add(href)
        # 注意：这里不设 source —— 列表页上的来源/媒体名属于「非正文位置」，不得使用
        out.append({"url": href, "title": title, "time_text": time_text})
    return out


def _fetch_page_crawlee(url: str) -> list[dict] | None:
    """主路径：crawlee BeautifulSoupCrawler 抓取页面并解析。失败返回 None。"""
    t0 = time.time()
    try:
        import asyncio
        try:
            from crawlee.crawlers import BeautifulSoupCrawler, BeautifulSoupCrawlingContext
        except ImportError:  # 旧版 crawlee 兼容
            from crawlee.beautifulsoup_crawler import (  # type: ignore
                BeautifulSoupCrawler, BeautifulSoupCrawlingContext)

        items: list[dict] = []

        async def _run():
            crawler = BeautifulSoupCrawler(
                max_requests_per_crawl=1,
                max_request_retries=3,
                request_handler_timeout=dt.timedelta(seconds=30),
            )

            @crawler.router.default_handler
            async def handler(context: BeautifulSoupCrawlingContext) -> None:
                items.extend(_parse_links(str(context.soup)))

            # 带上 UA / Referer，避免被站点拒绝
            try:
                from crawlee import Request
                await crawler.run([Request.from_url(url, headers=HEADERS)])
            except Exception:
                await crawler.run([url])

        asyncio.run(_run())
        if not items:
            raise RuntimeError("crawlee 未解析到条目")
        _track("crawlee", True, (time.time() - t0) * 1000)
        return items
    except Exception as e:  # 未安装 / API 不兼容 / 运行异常 → 交给兜底
        _track("crawlee", False, (time.time() - t0) * 1000, f"{type(e).__name__}: {e}")
        return None


def _fetch_page_requests(url: str) -> list[dict] | None:
    """兜底路径：requests + BeautifulSoup。"""
    t0 = time.time()
    try:
        r = requests.get(url, headers=HEADERS, timeout=12)
        r.raise_for_status()
        items = _parse_links(_decode_html(r))
        if not items:
            raise RuntimeError("未解析到条目")
        _track("requests", True, (time.time() - t0) * 1000)
        return items
    except Exception as e:
        _track("requests", False, (time.time() - t0) * 1000, f"{type(e).__name__}: {e}")
        return None


def _fetch_roll_api() -> list[dict]:
    """补充源：滚动新闻 JSON，字段完整（含摘要、来源、时间戳）。"""
    t0 = time.time()
    try:
        r = requests.get(ROLL_API, headers=HEADERS, timeout=12)
        r.raise_for_status()
        data = r.json()["result"]["data"]
        out = []
        for x in data:
            title = (x.get("title") or "").strip()
            url = x.get("url") or ""
            if not title or not url:
                continue
            out.append({
                "url": url,
                "title": title,
                "summary": (x.get("intro") or x.get("summary") or "").strip(),
                # 接口里的 media_name 属于外部配置字段，按约定不采纳
                "ts": int(x.get("ctime") or 0) or None,
            })
        _track("roll_api", True, (time.time() - t0) * 1000)
        return out
    except Exception as e:
        _track("roll_api", False, (time.time() - t0) * 1000, f"{type(e).__name__}: {e}")
        return []


def fetch_news(max_items: int = 60, min_relevance: float = 0.34,
               max_age_days: int = 7) -> tuple[list[dict], dict]:
    """抓取 + 归一化 + 信号抽取。返回 (items, health)。

    items 字段：id/url/title/summary/source/published_at/category/keywords/
               relevance/sentiment/impact/horizon/reason

    source 只来自文章正文的标注/提及，正文未标注则为空字符串。
    """
    page_items = _fetch_page_crawlee(FOREX_PAGE)
    if page_items is None:
        page_items = _fetch_page_requests(FOREX_PAGE)
    page_items = page_items or []
    roll_items = _fetch_roll_api()

    # 去重（页面条目无 summary，用 API 条目补全）
    merged: dict[str, dict] = {}
    for it in page_items:
        merged.setdefault(it["url"], {**it, "_src": "page"})
    for it in roll_items:
        cur = merged.get(it["url"])
        if cur is None:
            merged[it["url"]] = {**it, "_src": "roll"}
        else:
            if not cur.get("summary") and it.get("summary"):
                cur["summary"] = it["summary"]
            if not cur.get("ts") and it.get("ts"):
                cur["ts"] = it["ts"]

    items = []
    for it in merged.values():
        title = (it.get("title") or "").strip()
        summary = (it.get("summary") or "").strip()
        if signals.is_noise(title):        # 过滤"汇率查询/换算"等工具页
            continue
        rel = signals.relevance(title, summary)
        # 滚动接口是综合流、噪音更大，阈值上调
        threshold = min_relevance + (0.12 if it.get("_src") == "roll" else 0.0)
        if rel < threshold:
            continue
        pub = signals.parse_published(it.get("url"), it.get("time_text"), it.get("ts"))
        if not signals.is_valid(pub, max_age_days):
            continue
        sig = signals.extract(title, summary)
        items.append({
            "id": _news_id(it["url"]),
            "url": it["url"],
            "title": title,
            "summary": summary[:300],
            "source": "",     # 占位，稍后只从正文解析填充；不做任何跨位置兜底
            "published_at": pub,
            "category": sig["category"],
            "keywords": sig["reasons"],
            "relevance": rel,
            "sentiment": sig["sentiment"],
            "impact": sig["impact"],
            "horizon": sig["horizon"],
            "reason": "；".join(sig["reasons"][:5]),
        })

    items.sort(key=lambda x: x["published_at"], reverse=True)
    items = items[:max_items]
    _fill_sources(items)          # 来源：仅正文标注/提及，缺失留空
    return items, health_report()
