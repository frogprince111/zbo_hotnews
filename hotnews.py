#!/usr/bin/env python3
from __future__ import annotations

import argparse
import difflib
import html
import json
import math
import os
import re
import ssl
import sys
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


USER_AGENT = "HotNewsRadar/0.1 (+https://localhost)"
DEFAULT_TIMEOUT = 15


@dataclass
class Source:
    name: str
    url: str = ""
    category: str = "未分类"
    weight: float = 1.0
    enabled: bool = True
    type: str = "rss"
    headers: dict[str, str] = field(default_factory=dict)
    cookie_env: str = ""
    limit: int = 50


@dataclass
class Article:
    title: str
    url: str
    source: str
    category: str
    published_at: str | None
    summary: str = ""
    weight: float = 1.0


@dataclass
class Cluster:
    title: str
    category: str
    score: float
    keywords: list[str]
    articles: list[Article]


def main() -> int:
    args = parse_args()
    config_path = Path(args.config).expanduser()
    config = load_config(config_path)
    sources = [Source(**item) for item in config.get("sources", []) if item.get("enabled", True)]

    if not sources:
        print("没有启用的数据源，请检查配置文件。", file=sys.stderr)
        return 2

    now = datetime.now(timezone.utc)
    since = None if args.all_time else now - timedelta(hours=args.hours)

    articles: list[Article] = []
    errors: list[str] = []
    for source in sources:
        try:
            articles.extend(fetch_source(source, args))
        except Exception as exc:  # noqa: BLE001 - CLI should continue with other sources.
            errors.append(f"{source.name}: {exc}")

    filtered = filter_articles(articles, since)
    clusters = cluster_articles(filtered)
    ranked = sorted(clusters, key=lambda item: item.score, reverse=True)[: args.top]

    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d")
    md_path = out_dir / f"hotnews-{stamp}.md"
    json_path = out_dir / f"hotnews-{stamp}.json"
    html_path = out_dir / f"hotnews-{stamp}.html"
    index_path = out_dir / "index.html"

    md_path.write_text(render_markdown(ranked, articles, filtered, errors, args), encoding="utf-8")
    html_report = render_html(ranked, articles, filtered, errors, args)
    html_path.write_text(html_report, encoding="utf-8")
    index_path.write_text(html_report, encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "total_articles": len(articles),
                "filtered_articles": len(filtered),
                "errors": errors,
                "clusters": [cluster_to_json(item) for item in ranked],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"已生成 Markdown: {md_path}")
    print(f"已生成网页: {index_path}")
    print(f"已生成 JSON: {json_path}")
    if errors:
        print("\n部分来源抓取失败：", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="统计每日热点消息并生成日报。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--config", default="sources.example.json", help="数据源配置文件")
    parser.add_argument("--out", default="reports", help="报告输出目录")
    parser.add_argument("--hours", type=int, default=24, help="统计最近多少小时")
    parser.add_argument("--top", type=int, default=20, help="输出热点数量")
    parser.add_argument("--all-time", action="store_true", help="不过滤发布时间")
    parser.add_argument("--insecure", action="store_true", help="跳过 HTTPS 证书校验，仅用于本地证书链异常时")
    return parser.parse_args()


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"配置文件不存在: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def fetch_source(source: Source, args: argparse.Namespace) -> list[Article]:
    if source.type == "zhihu_hotlist":
        return fetch_zhihu_hotlist(source, args)
    return fetch_feed_source(source, args)


def fetch_feed_source(source: Source, args: argparse.Namespace) -> list[Article]:
    payload = fetch_payload(source, args)
    root = ET.fromstring(payload)
    if root.tag.lower().endswith("feed"):
        return parse_atom(root, source)
    return parse_rss(root, source)


def fetch_payload(source: Source, args: argparse.Namespace) -> bytes:
    if not source.url:
        raise ValueError("缺少 url")
    request = urllib.request.Request(source.url, headers=request_headers(source))
    context = ssl._create_unverified_context() if args.insecure else None
    with urllib.request.urlopen(request, timeout=DEFAULT_TIMEOUT, context=context) as response:
        return response.read()


def request_headers(source: Source) -> dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/json, text/xml, */*",
    }
    headers.update(source.headers)
    if source.cookie_env:
        cookie = os.environ.get(source.cookie_env, "")
        if not cookie:
            raise ValueError(f"环境变量 {source.cookie_env} 未设置，无法读取需要 Cookie 的来源")
        headers["Cookie"] = cookie
    return headers


def fetch_zhihu_hotlist(source: Source, args: argparse.Namespace) -> list[Article]:
    if not source.url:
        source.url = f"https://www.zhihu.com/api/v3/feed/topstory/hot-lists/total?limit={source.limit}&desktop=true"
    payload = fetch_payload(source, args)
    data = json.loads(payload.decode("utf-8"))
    items = data.get("data", [])
    if not isinstance(items, list):
        raise ValueError("知乎热榜返回结构不符合预期")
    return [article for item in items if (article := parse_zhihu_item(item, source))]


def parse_rss(root: ET.Element, source: Source) -> list[Article]:
    items = root.findall(".//item")
    articles = []
    for item in items:
        title = text_of(item, "title")
        url = text_of(item, "link") or text_of(item, "guid")
        published = parse_date(text_of(item, "pubDate") or text_of(item, "date"))
        summary = strip_html(text_of(item, "description"))
        if title and url:
            articles.append(make_article(title, url, published, summary, source))
    return articles


def parse_atom(root: ET.Element, source: Source) -> list[Article]:
    ns = namespace(root)
    entries = root.findall(f".//{{{ns}}}entry") if ns else root.findall(".//entry")
    articles = []
    for entry in entries:
        title = text_of(entry, "title")
        url = atom_link(entry, ns)
        published = parse_date(text_of(entry, "published") or text_of(entry, "updated"))
        summary = strip_html(text_of(entry, "summary") or text_of(entry, "content"))
        if title and url:
            articles.append(make_article(title, url, published, summary, source))
    return articles


def parse_zhihu_item(item: dict[str, Any], source: Source) -> Article | None:
    target = item.get("target") or {}
    if not isinstance(target, dict):
        return None

    title = (
        target.get("title")
        or nested_text(target, "question", "title")
        or nested_text(target, "article", "title")
        or item.get("title")
    )
    if not title:
        return None

    url = zhihu_url(target)
    summary = (
        target.get("excerpt")
        or target.get("excerpt_new")
        or target.get("detail_text")
        or item.get("detail_text")
        or ""
    )
    published = parse_unix_date(
        first_number(target.get("updated_time"), target.get("created_time"), target.get("created"))
    )
    return make_article(title, url, published, summary, source)


def nested_text(data: dict[str, Any], *keys: str) -> str:
    value = nested_value(data, *keys)
    return value if isinstance(value, str) else ""


def nested_value(data: dict[str, Any], *keys: str) -> Any:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def zhihu_url(target: dict[str, Any]) -> str:
    url = target.get("url") or nested_text(target, "question", "url") or ""
    target_type = target.get("type", "")
    target_id = target.get("id")
    question_id = nested_value(target, "question", "id")

    if isinstance(url, str) and url.startswith("https://www.zhihu.com/"):
        return url
    if isinstance(question_id, (int, str)) and str(question_id):
        return f"https://www.zhihu.com/question/{question_id}"
    if target_type == "article" and target_id:
        return f"https://zhuanlan.zhihu.com/p/{target_id}"
    if target_id:
        return f"https://www.zhihu.com/question/{target_id}"
    return "https://www.zhihu.com/hot"


def first_number(*values: Any) -> int | float | None:
    for value in values:
        if isinstance(value, int | float):
            return value
    return None


def parse_unix_date(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None


def make_article(title: str, url: str, published: datetime | None, summary: str, source: Source) -> Article:
    return Article(
        title=normalize_spaces(title),
        url=canonical_url(url),
        source=source.name,
        category=source.category,
        published_at=published.isoformat() if published else None,
        summary=normalize_spaces(summary)[:240],
        weight=source.weight,
    )


def text_of(node: ET.Element, tag_name: str) -> str:
    for child in list(node):
        local = child.tag.rsplit("}", 1)[-1]
        if local == tag_name and child.text:
            return child.text.strip()
    return ""


def atom_link(entry: ET.Element, ns: str) -> str:
    tag = f"{{{ns}}}link" if ns else "link"
    fallback = ""
    for link in entry.findall(tag):
        href = link.attrib.get("href", "")
        rel = link.attrib.get("rel", "alternate")
        if href and rel == "alternate":
            return href
        fallback = fallback or href
    return fallback


def namespace(root: ET.Element) -> str:
    if root.tag.startswith("{"):
        return root.tag[1:].split("}", 1)[0]
    return ""


def parse_date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def filter_articles(articles: list[Article], since: datetime | None) -> list[Article]:
    if since is None:
        return dedupe_articles(articles)
    kept = []
    for article in articles:
        if article.published_at is None:
            kept.append(article)
            continue
        published = datetime.fromisoformat(article.published_at)
        if published >= since:
            kept.append(article)
    return dedupe_articles(kept)


def dedupe_articles(articles: list[Article]) -> list[Article]:
    seen: set[str] = set()
    unique = []
    for article in articles:
        key = article.url or normalize_title(article.title)
        if key not in seen:
            unique.append(article)
            seen.add(key)
    return unique


def cluster_articles(articles: list[Article]) -> list[Cluster]:
    clusters: list[Cluster] = []
    for article in sorted(articles, key=article_recency, reverse=True):
        tokens = keywords(article.title)
        match = find_cluster(clusters, article, tokens)
        if match:
            match.articles.append(article)
            match.keywords = top_keywords(match.keywords + tokens)
            match.title = best_title(match.articles)
            match.score = score_cluster(match)
        else:
            cluster = Cluster(
                title=article.title,
                category=article.category,
                score=0.0,
                keywords=top_keywords(tokens),
                articles=[article],
            )
            cluster.score = score_cluster(cluster)
            clusters.append(cluster)
    return clusters


def find_cluster(clusters: list[Cluster], article: Article, tokens: list[str]) -> Cluster | None:
    article_title = normalize_title(article.title)
    token_set = set(tokens)
    for cluster in clusters:
        cluster_title = normalize_title(cluster.title)
        if article_title in cluster_title or cluster_title in article_title:
            return cluster
        cluster_tokens = set(cluster.keywords)
        shared_tokens = token_set & cluster_tokens
        title_similarity = difflib.SequenceMatcher(None, article_title, cluster_title).ratio()
        if jaccard(token_set, cluster_tokens) >= 0.22:
            return cluster
        if shared_tokens and title_similarity >= 0.28:
            return cluster
    return None


def score_cluster(cluster: Cluster) -> float:
    source_count = len({article.source for article in cluster.articles})
    category_count = len({article.category for article in cluster.articles})
    weight_sum = sum(max(article.weight, 0.1) for article in cluster.articles)
    recency_bonus = max(article_recency(article) for article in cluster.articles) * 0.8
    return round(weight_sum * 10 + source_count * 4 + category_count * 1.5 + recency_bonus, 2)


def article_recency(article: Article) -> float:
    if not article.published_at:
        return 0.5
    published = datetime.fromisoformat(article.published_at)
    age_hours = max((datetime.now(timezone.utc) - published).total_seconds() / 3600, 0)
    return math.exp(-age_hours / 24)


def best_title(articles: list[Article]) -> str:
    return max(articles, key=lambda item: (item.weight, len(item.title))).title


def keywords(text: str) -> list[str]:
    normalized = normalize_title(text)
    english = re.findall(r"[a-z0-9][a-z0-9-]{2,}", normalized)
    cjk = re.findall(r"[\u4e00-\u9fff]{2,}", normalized)
    chunks: list[str] = []
    for item in cjk:
        if len(item) <= 3:
            chunks.append(item)
        else:
            for size in (2, 3, 4):
                chunks.extend(item[index : index + size] for index in range(0, len(item) - size + 1))
    return top_keywords(english + chunks, limit=20)


def top_keywords(items: list[str], limit: int = 12) -> list[str]:
    counts: dict[str, int] = {}
    for item in items:
        if item in STOPWORDS or len(item) < 2:
            continue
        counts[item] = counts.get(item, 0) + 1
    return [item for item, _ in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]]


def jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def canonical_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url.strip())
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    query = [(key, value) for key, value in query if not key.lower().startswith("utm_")]
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc.lower(), parsed.path, urllib.parse.urlencode(query), "")
    )


def normalize_title(text: str) -> str:
    text = strip_html(text).lower()
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text)
    return normalize_spaces(text)


def normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text or "")


def render_markdown(
    clusters: list[Cluster],
    total_articles: list[Article],
    filtered_articles: list[Article],
    errors: list[str],
    args: argparse.Namespace,
) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    window = "全部时间" if args.all_time else f"最近 {args.hours} 小时"
    lines = [
        "# 每日热点日报",
        "",
        f"- 生成时间：{now}",
        f"- 统计窗口：{window}",
        f"- 原始消息：{len(total_articles)} 条",
        f"- 纳入统计：{len(filtered_articles)} 条",
        "",
        "## 热点排行",
        "",
    ]
    if not clusters:
        lines.append("暂无可统计热点。")
    for index, cluster in enumerate(clusters, 1):
        sources = "、".join(sorted({article.source for article in cluster.articles}))
        lines.extend(
            [
                f"### {index}. {cluster.title}",
                "",
                f"- 热点指数：{cluster.score}",
                f"- 分类：{cluster.category}",
                f"- 相关消息：{len(cluster.articles)} 条",
                f"- 来源：{sources}",
                f"- 关键词：{'、'.join(display_keywords(cluster)) or '无'}",
                "",
            ]
        )
        for article in cluster.articles[:5]:
            published = pretty_date(article.published_at)
            lines.append(f"  - [{article.title}]({article.url})（{article.source}，{published}）")
        lines.append("")
    if errors:
        lines.extend(["## 抓取失败", ""])
        lines.extend(f"- {error}" for error in errors)
        lines.append("")
    return "\n".join(lines)


def render_html(
    clusters: list[Cluster],
    total_articles: list[Article],
    filtered_articles: list[Article],
    errors: list[str],
    args: argparse.Namespace,
) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    window = "全部时间" if args.all_time else f"最近 {args.hours} 小时"
    categories = sorted({cluster.category for cluster in clusters})
    category_tabs = "".join(
        f'<button class="tab" type="button" data-category="{escape(category)}">{escape(category)}</button>'
        for category in categories
    )
    cluster_cards = "\n".join(render_cluster_card(index, cluster) for index, cluster in enumerate(clusters, 1))
    error_block = render_error_block(errors)
    empty_state = '<section class="empty">暂无可统计热点。</section>' if not clusters else ""
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>每日热点看板</title>
  <style>
    :root {{
      --bg: #f6f7f9;
      --panel: #ffffff;
      --text: #18202a;
      --muted: #697386;
      --line: #dfe4ea;
      --accent: #126a66;
      --accent-strong: #0d4f4c;
      --warm: #b5531d;
      --chip: #eef3f3;
      --shadow: 0 10px 30px rgba(24, 32, 42, 0.08);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      color: var(--text);
      background: var(--bg);
      line-height: 1.5;
    }}
    a {{ color: inherit; text-decoration: none; }}
    .shell {{ max-width: 1180px; margin: 0 auto; padding: 24px; }}
    .topbar {{
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 20px;
      padding: 8px 0 22px;
      border-bottom: 1px solid var(--line);
    }}
    h1 {{ margin: 0; font-size: 28px; line-height: 1.2; letter-spacing: 0; }}
    .subline {{ margin-top: 8px; color: var(--muted); font-size: 14px; }}
    .actions {{ display: flex; gap: 10px; flex-wrap: wrap; justify-content: flex-end; }}
    .action {{
      display: inline-flex;
      align-items: center;
      min-height: 36px;
      padding: 0 12px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: var(--panel);
      color: var(--text);
      font-size: 14px;
      box-shadow: 0 2px 8px rgba(24, 32, 42, 0.04);
    }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin: 22px 0;
    }}
    .stat {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 14px 16px;
      box-shadow: 0 4px 18px rgba(24, 32, 42, 0.05);
    }}
    .stat span {{ display: block; color: var(--muted); font-size: 13px; }}
    .stat strong {{ display: block; margin-top: 4px; font-size: 24px; line-height: 1.2; }}
    .toolbar {{
      display: grid;
      grid-template-columns: minmax(240px, 1fr) auto;
      gap: 12px;
      align-items: center;
      margin: 20px 0;
    }}
    .search {{
      width: 100%;
      height: 42px;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 0 14px;
      font-size: 15px;
      background: var(--panel);
    }}
    .tabs {{ display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }}
    .tab {{
      min-height: 36px;
      padding: 0 12px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: var(--panel);
      color: var(--muted);
      cursor: pointer;
      font-size: 14px;
    }}
    .tab.active {{ color: #fff; background: var(--accent); border-color: var(--accent); }}
    .hotlist {{ display: grid; gap: 14px; }}
    .hotitem {{
      display: grid;
      grid-template-columns: 58px minmax(0, 1fr) 120px;
      gap: 16px;
      align-items: start;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
      box-shadow: var(--shadow);
    }}
    .rank {{
      width: 42px;
      height: 42px;
      display: grid;
      place-items: center;
      border-radius: 6px;
      background: #f4efe9;
      color: var(--warm);
      font-weight: 700;
      font-size: 18px;
    }}
    .hotitem h2 {{ margin: 0; font-size: 18px; line-height: 1.35; letter-spacing: 0; }}
    .meta {{ display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0; color: var(--muted); font-size: 13px; }}
    .pill {{ display: inline-flex; align-items: center; min-height: 24px; padding: 0 8px; border-radius: 999px; background: var(--chip); }}
    .keywords {{ display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0 12px; }}
    .keyword {{ font-size: 12px; color: var(--accent-strong); background: #e6f1ef; padding: 3px 7px; border-radius: 999px; }}
    .articles {{ margin: 0; padding: 0; list-style: none; display: grid; gap: 8px; }}
    .articles a {{ color: #1d4f91; }}
    .articles a:hover {{ text-decoration: underline; }}
    .article-meta {{ color: var(--muted); font-size: 12px; margin-left: 4px; }}
    .score {{ text-align: right; }}
    .score strong {{ display: block; font-size: 24px; line-height: 1.2; color: var(--accent-strong); }}
    .score span {{ color: var(--muted); font-size: 12px; }}
    .errors, .empty {{
      margin-top: 18px;
      background: #fff7ed;
      border: 1px solid #fed7aa;
      border-radius: 8px;
      padding: 14px 16px;
      color: #7c2d12;
    }}
    .errors h2 {{ margin: 0 0 8px; font-size: 16px; }}
    .errors ul {{ margin: 0; padding-left: 20px; }}
    .hidden {{ display: none; }}
    @media (max-width: 760px) {{
      .shell {{ padding: 16px; }}
      .topbar {{ display: block; }}
      .actions {{ justify-content: flex-start; margin-top: 14px; }}
      .stats {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .toolbar {{ grid-template-columns: 1fr; }}
      .tabs {{ justify-content: flex-start; }}
      .hotitem {{ grid-template-columns: 44px minmax(0, 1fr); }}
      .score {{ grid-column: 2; text-align: left; }}
      h1 {{ font-size: 24px; }}
      .hotitem h2 {{ font-size: 16px; }}
    }}
  </style>
</head>
<body>
  <main class="shell">
    <header class="topbar">
      <div>
        <h1>每日热点看板</h1>
        <div class="subline">生成时间：{escape(now)} · 统计窗口：{escape(window)}</div>
      </div>
      <nav class="actions">
        <a class="action" href="./index.html">最新网页</a>
        <a class="action" href="./">报告目录</a>
      </nav>
    </header>
    <section class="stats">
      <div class="stat"><span>原始消息</span><strong>{len(total_articles)}</strong></div>
      <div class="stat"><span>纳入统计</span><strong>{len(filtered_articles)}</strong></div>
      <div class="stat"><span>热点数量</span><strong>{len(clusters)}</strong></div>
      <div class="stat"><span>抓取失败</span><strong>{len(errors)}</strong></div>
    </section>
    <section class="toolbar">
      <input class="search" id="searchInput" type="search" placeholder="搜索标题、来源、关键词">
      <div class="tabs">
        <button class="tab active" type="button" data-category="全部">全部</button>
        {category_tabs}
      </div>
    </section>
    {empty_state}
    <section class="hotlist" id="hotlist">
      {cluster_cards}
    </section>
    {error_block}
  </main>
  <script>
    const searchInput = document.querySelector("#searchInput");
    const tabs = Array.from(document.querySelectorAll(".tab"));
    const cards = Array.from(document.querySelectorAll(".hotitem"));
    let activeCategory = "全部";

    function applyFilters() {{
      const query = searchInput.value.trim().toLowerCase();
      cards.forEach((card) => {{
        const matchesCategory = activeCategory === "全部" || card.dataset.category === activeCategory;
        const matchesQuery = !query || card.dataset.search.includes(query);
        card.classList.toggle("hidden", !(matchesCategory && matchesQuery));
      }});
    }}

    searchInput.addEventListener("input", applyFilters);
    tabs.forEach((tab) => {{
      tab.addEventListener("click", () => {{
        tabs.forEach((item) => item.classList.remove("active"));
        tab.classList.add("active");
        activeCategory = tab.dataset.category;
        applyFilters();
      }});
    }});
  </script>
</body>
</html>
"""


def render_cluster_card(index: int, cluster: Cluster) -> str:
    sources = "、".join(sorted({article.source for article in cluster.articles}))
    words = display_keywords(cluster)
    keyword_html = "".join(f'<span class="keyword">{escape(word)}</span>' for word in words)
    article_items = "\n".join(render_article_item(article) for article in cluster.articles[:5])
    search_text = " ".join(
        [cluster.title, cluster.category, sources, " ".join(words)]
        + [article.title for article in cluster.articles]
    ).lower()
    return f"""<article class="hotitem" data-category="{escape(cluster.category)}" data-search="{escape(search_text)}">
  <div class="rank">{index}</div>
  <div>
    <h2>{escape(cluster.title)}</h2>
    <div class="meta">
      <span class="pill">{escape(cluster.category)}</span>
      <span class="pill">{len(cluster.articles)} 条相关消息</span>
      <span class="pill">{escape(sources)}</span>
    </div>
    <div class="keywords">{keyword_html}</div>
    <ul class="articles">
      {article_items}
    </ul>
  </div>
  <div class="score"><strong>{cluster.score}</strong><span>热点指数</span></div>
</article>"""


def render_article_item(article: Article) -> str:
    published = pretty_date(article.published_at)
    return (
        f'<li><a href="{escape(article.url)}" target="_blank" rel="noreferrer">'
        f'{escape(article.title)}</a><span class="article-meta">({escape(article.source)}，{escape(published)})</span></li>'
    )


def render_error_block(errors: list[str]) -> str:
    if not errors:
        return ""
    items = "".join(f"<li>{escape(error)}</li>" for error in errors)
    return f'<section class="errors"><h2>抓取失败</h2><ul>{items}</ul></section>'


def escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def pretty_date(value: str | None) -> str:
    if not value:
        return "未知时间"
    return datetime.fromisoformat(value).astimezone().strftime("%m-%d %H:%M")


def display_keywords(cluster: Cluster) -> list[str]:
    counts: dict[str, int] = {}
    for article in cluster.articles:
        for item in keywords(article.title):
            counts[item] = counts.get(item, 0) + 1
    repeated = {key: value for key, value in counts.items() if value > 1}
    candidates = repeated or counts
    picked: list[str] = []
    for item, _ in sorted(candidates.items(), key=lambda pair: (-pair[1], -len(pair[0]), pair[0])):
        if any(item != other and item in other for other in picked):
            continue
        picked.append(item)
        if len(picked) == 8:
            break
    return picked


def cluster_to_json(cluster: Cluster) -> dict[str, Any]:
    data = asdict(cluster)
    data["articles"] = [asdict(article) for article in cluster.articles]
    return data


STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "this",
    "that",
    "http",
    "https",
    "新闻",
    "视频",
    "最新",
    "消息",
    "报道",
    "一个",
    "什么",
    "如何",
    "为何",
}


if __name__ == "__main__":
    raise SystemExit(main())
