#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"
CONFIG = ROOT / "sources.example.json"
DEFAULT_PORT = 8765
DEFAULT_HOST = "127.0.0.1"


class HotNewsHandler(BaseHTTPRequestHandler):
    server_version = "HotNewsServer/0.1"

    def do_GET(self) -> None:
        if self.path in {"/", "/index.html"}:
            self.send_html(render_app())
            return
        if self.path == "/api/latest":
            self.send_json(latest_payload())
            return
        if self.path.startswith("/reports/"):
            self.serve_report_file()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        if self.path != "/api/refresh":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        result = refresh_reports()
        status = HTTPStatus.OK if result["ok"] else HTTPStatus.INTERNAL_SERVER_ERROR
        self.send_json(result, status=status)

    def log_message(self, format: str, *args: Any) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] {self.address_string()} {format % args}")

    def send_html(self, body: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, data: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def serve_report_file(self) -> None:
        relative = unquote(self.path.removeprefix("/reports/")).split("?", 1)[0]
        target = (REPORTS / relative).resolve()
        if not str(target).startswith(str(REPORTS.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Report not found")
            return
        content_type = "text/plain; charset=utf-8"
        if target.suffix == ".html":
            content_type = "text/html; charset=utf-8"
        elif target.suffix == ".json":
            content_type = "application/json; charset=utf-8"
        elif target.suffix == ".md":
            content_type = "text/markdown; charset=utf-8"
        payload = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def refresh_reports() -> dict[str, Any]:
    REPORTS.mkdir(exist_ok=True)
    command = [
        sys.executable,
        str(ROOT / "hotnews.py"),
        "--config",
        str(CONFIG),
        "--out",
        str(REPORTS),
        "--hours",
        "24",
        "--top",
        "20",
        "--insecure",
    ]
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=90)
    payload = latest_payload()
    payload.update(
        {
            "ok": completed.returncode == 0,
            "stdout": completed.stdout.strip(),
            "stderr": completed.stderr.strip(),
        }
    )
    return payload


def latest_payload() -> dict[str, Any]:
    REPORTS.mkdir(exist_ok=True)
    files = sorted(REPORTS.glob("hotnews-*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    if not files:
        return {
            "ok": True,
            "has_report": False,
            "message": "还没有生成热点数据，请点击获取最新热点。",
            "generated_at": None,
            "total_articles": 0,
            "filtered_articles": 0,
            "errors": [],
            "clusters": [],
            "report_links": {},
        }
    data = json.loads(files[0].read_text(encoding="utf-8"))
    stem = files[0].stem
    data.update(
        {
            "ok": True,
            "has_report": True,
            "report_links": {
                "html": f"/reports/{stem}.html",
                "json": f"/reports/{stem}.json",
                "markdown": f"/reports/{stem}.md",
                "snapshot": "/reports/index.html",
            },
        }
    )
    return data


def render_app() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>热点雷达</title>
  <style>
    :root {
      --bg: #f5f6f8;
      --panel: #ffffff;
      --text: #18202a;
      --muted: #667085;
      --line: #dce3ea;
      --accent: #11645f;
      --accent-dark: #0b4f4b;
      --warn: #a54b16;
      --chip: #edf4f3;
      --danger: #9f1d1d;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      line-height: 1.5;
    }
    a { color: #1d4f91; text-decoration: none; }
    a:hover { text-decoration: underline; }
    .shell { max-width: 1180px; margin: 0 auto; padding: 24px; }
    .topbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 20px;
      padding-bottom: 20px;
      border-bottom: 1px solid var(--line);
    }
    h1 { margin: 0; font-size: 28px; line-height: 1.2; letter-spacing: 0; }
    .subline { margin-top: 8px; color: var(--muted); font-size: 14px; }
    .button {
      min-height: 40px;
      padding: 0 16px;
      border: 1px solid var(--accent);
      border-radius: 6px;
      background: var(--accent);
      color: #fff;
      font-size: 15px;
      cursor: pointer;
    }
    .button:disabled { cursor: wait; opacity: 0.72; }
    .stats {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin: 20px 0;
    }
    .stat {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 14px 16px;
    }
    .stat span { display: block; color: var(--muted); font-size: 13px; }
    .stat strong { display: block; margin-top: 4px; font-size: 24px; line-height: 1.2; }
    .toolbar {
      display: grid;
      grid-template-columns: minmax(220px, 1fr) auto;
      gap: 12px;
      align-items: center;
      margin: 18px 0;
    }
    .search {
      width: 100%;
      height: 42px;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 0 14px;
      font-size: 15px;
      background: var(--panel);
    }
    .links { display: flex; gap: 10px; flex-wrap: wrap; justify-content: flex-end; }
    .links a {
      display: inline-flex;
      align-items: center;
      min-height: 36px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: var(--panel);
      padding: 0 12px;
      color: var(--text);
      font-size: 14px;
    }
    .status {
      margin: 0 0 16px;
      color: var(--muted);
      font-size: 14px;
      min-height: 22px;
    }
    .hotlist { display: grid; gap: 14px; }
    .card {
      display: grid;
      grid-template-columns: 52px minmax(0, 1fr) 116px;
      gap: 16px;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
    }
    .rank {
      width: 42px;
      height: 42px;
      display: grid;
      place-items: center;
      border-radius: 6px;
      background: #f4efe9;
      color: var(--warn);
      font-weight: 700;
      font-size: 18px;
    }
    .card h2 { margin: 0; font-size: 18px; line-height: 1.35; letter-spacing: 0; }
    .meta, .keywords { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
    .pill, .keyword {
      display: inline-flex;
      align-items: center;
      min-height: 24px;
      padding: 0 8px;
      border-radius: 999px;
      background: var(--chip);
      color: var(--muted);
      font-size: 12px;
    }
    .keyword { color: var(--accent-dark); background: #e3f1ef; }
    .articles { margin: 12px 0 0; padding: 0; list-style: none; display: grid; gap: 8px; }
    .article-meta { color: var(--muted); font-size: 12px; margin-left: 4px; }
    .score { text-align: right; }
    .score strong { display: block; color: var(--accent-dark); font-size: 24px; line-height: 1.2; }
    .score span { color: var(--muted); font-size: 12px; }
    .empty, .errors {
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--panel);
      padding: 16px;
      color: var(--muted);
    }
    .errors { border-color: #f3b4b4; color: var(--danger); margin-top: 16px; }
    .hidden { display: none; }
    @media (max-width: 760px) {
      .shell { padding: 16px; }
      .topbar { display: block; }
      .button { margin-top: 14px; width: 100%; }
      .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .toolbar { grid-template-columns: 1fr; }
      .links { justify-content: flex-start; }
      .card { grid-template-columns: 44px minmax(0, 1fr); }
      .score { grid-column: 2; text-align: left; }
    }
  </style>
</head>
<body>
  <main class="shell">
    <header class="topbar">
      <div>
        <h1>热点雷达</h1>
        <div class="subline" id="subline">打开页面后点击按钮获取最新热点</div>
      </div>
      <button class="button" id="refreshButton" type="button">获取最新热点</button>
    </header>
    <section class="stats">
      <div class="stat"><span>原始消息</span><strong id="totalArticles">0</strong></div>
      <div class="stat"><span>纳入统计</span><strong id="filteredArticles">0</strong></div>
      <div class="stat"><span>热点数量</span><strong id="clusterCount">0</strong></div>
      <div class="stat"><span>抓取失败</span><strong id="errorCount">0</strong></div>
    </section>
    <section class="toolbar">
      <input class="search" id="searchInput" type="search" placeholder="搜索标题、来源、关键词">
      <div class="links" id="reportLinks"></div>
    </section>
    <p class="status" id="statusText"></p>
    <section class="hotlist" id="hotlist"></section>
    <section class="errors hidden" id="errors"></section>
  </main>
  <script>
    const state = { clusters: [] };
    const refreshButton = document.querySelector("#refreshButton");
    const searchInput = document.querySelector("#searchInput");
    const hotlist = document.querySelector("#hotlist");
    const statusText = document.querySelector("#statusText");
    const errors = document.querySelector("#errors");

    function escapeHtml(value) {
      return String(value ?? "").replace(/[&<>"']/g, (char) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }[char]));
    }

    function formatTime(value) {
      if (!value) return "未知时间";
      const date = new Date(value);
      if (Number.isNaN(date.getTime())) return "未知时间";
      return date.toLocaleString("zh-CN", { hour12: false });
    }

    function render(data) {
      state.clusters = data.clusters || [];
      document.querySelector("#totalArticles").textContent = data.total_articles || 0;
      document.querySelector("#filteredArticles").textContent = data.filtered_articles || 0;
      document.querySelector("#clusterCount").textContent = state.clusters.length;
      document.querySelector("#errorCount").textContent = (data.errors || []).length;
      document.querySelector("#subline").textContent = data.generated_at
        ? `最新生成：${formatTime(data.generated_at)}`
        : "还没有生成热点数据";
      renderLinks(data.report_links || {});
      renderErrors(data.errors || []);
      renderCards();
      if (!state.clusters.length) {
        hotlist.innerHTML = `<section class="empty">${escapeHtml(data.message || "暂无热点数据。")}</section>`;
      }
    }

    function renderLinks(links) {
      const items = [
        ["HTML 快照", links.html],
        ["Markdown", links.markdown],
        ["JSON", links.json],
      ].filter((item) => item[1]);
      document.querySelector("#reportLinks").innerHTML = items
        .map(([label, href]) => `<a href="${escapeHtml(href)}" target="_blank" rel="noreferrer">${escapeHtml(label)}</a>`)
        .join("");
    }

    function renderErrors(items) {
      errors.classList.toggle("hidden", !items.length);
      errors.innerHTML = items.length
        ? `<strong>部分来源抓取失败</strong><ul>${items.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>`
        : "";
    }

    function renderCards() {
      const query = searchInput.value.trim().toLowerCase();
      const cards = state.clusters
        .map((cluster, index) => ({ cluster, index }))
        .filter(({ cluster }) => !query || searchableText(cluster).includes(query))
        .map(({ cluster, index }) => cardHtml(cluster, index + 1));
      hotlist.innerHTML = cards.join("") || '<section class="empty">没有匹配的热点。</section>';
    }

    function searchableText(cluster) {
      const articles = (cluster.articles || []).map((item) => `${item.title} ${item.source}`).join(" ");
      return `${cluster.title} ${cluster.category} ${(cluster.keywords || []).join(" ")} ${articles}`.toLowerCase();
    }

    function cardHtml(cluster, rank) {
      const articles = (cluster.articles || []).slice(0, 5).map((article) => `
        <li><a href="${escapeHtml(article.url)}" target="_blank" rel="noreferrer">${escapeHtml(article.title)}</a>
          <span class="article-meta">(${escapeHtml(article.source)}，${formatTime(article.published_at)})</span></li>
      `).join("");
      const sources = [...new Set((cluster.articles || []).map((article) => article.source))].join("、");
      const keywords = (cluster.keywords || []).slice(0, 8)
        .map((word) => `<span class="keyword">${escapeHtml(word)}</span>`).join("");
      return `<article class="card">
        <div class="rank">${rank}</div>
        <div>
          <h2>${escapeHtml(cluster.title)}</h2>
          <div class="meta">
            <span class="pill">${escapeHtml(cluster.category)}</span>
            <span class="pill">${(cluster.articles || []).length} 条相关消息</span>
            <span class="pill">${escapeHtml(sources)}</span>
          </div>
          <div class="keywords">${keywords}</div>
          <ul class="articles">${articles}</ul>
        </div>
        <div class="score"><strong>${escapeHtml(cluster.score)}</strong><span>热点指数</span></div>
      </article>`;
    }

    async function loadLatest() {
      const response = await fetch("/api/latest");
      render(await response.json());
    }

    async function refresh() {
      refreshButton.disabled = true;
      refreshButton.textContent = "正在获取...";
      statusText.textContent = "正在抓取最新热点，通常需要十几秒。";
      try {
        const response = await fetch("/api/refresh", { method: "POST" });
        const data = await response.json();
        render(data);
        statusText.textContent = data.ok ? "热点已更新。" : "更新失败，请查看抓取失败信息。";
      } catch (error) {
        statusText.textContent = `更新失败：${error.message}`;
      } finally {
        refreshButton.disabled = false;
        refreshButton.textContent = "获取最新热点";
      }
    }

    refreshButton.addEventListener("click", refresh);
    searchInput.addEventListener("input", renderCards);
    loadLatest();
  </script>
</body>
</html>"""


def main() -> int:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", DEFAULT_PORT))
    host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else DEFAULT_HOST)
    REPORTS.mkdir(exist_ok=True)
    server = ThreadingHTTPServer((host, port), HotNewsHandler)
    display_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    print(f"热点服务已启动：http://{display_host}:{port}/")
    print("在网页端点击“获取最新热点”即可刷新。按 Ctrl+C 停止服务。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
