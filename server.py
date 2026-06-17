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
  <title>zbo 的信息情报站</title>
  <style>
    :root {
      --bg: #f2fbfb;
      --panel: rgba(255, 255, 255, 0.86);
      --text: #17343d;
      --muted: #668089;
      --line: #c9ebe6;
      --lace: #9fded7;
      --accent: #4fc3bd;
      --accent-dark: #2f8fc8;
      --accent-soft: #e9fbf8;
      --mint: #6bd6bb;
      --warn: #4a9ec9;
      --chip: #edf9f7;
      --danger: #b24d67;
      --shadow: 0 16px 36px rgba(47, 143, 200, 0.10);
      --title-font: "HanziPen SC", "Hannotate SC", "Yuanti SC", "STYuanti", "Comic Sans MS", "Nunito", "Chalkboard SE", "PingFang SC", "Microsoft YaHei", sans-serif;
      --body-font: "Nunito", "Comic Sans MS", "Chalkboard SE", "PingFang SC", "Microsoft YaHei", sans-serif;
    }
    body[data-theme="night"] {
      --bg: #071d24;
      --panel: rgba(13, 42, 50, 0.86);
      --text: #e6fbf7;
      --muted: #9fc4c8;
      --line: #255964;
      --lace: #58aeb0;
      --accent: #4fd1c5;
      --accent-dark: #3b82c4;
      --accent-soft: rgba(79, 209, 197, 0.14);
      --mint: #5ee0c2;
      --warn: #75d5ef;
      --chip: rgba(124, 218, 206, 0.12);
      --danger: #ff9db2;
      --shadow: 0 16px 42px rgba(0, 0, 0, 0.30);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background:
        radial-gradient(circle at 14% 10%, rgba(111, 211, 196, 0.22), transparent 26%),
        radial-gradient(circle at 86% 4%, rgba(126, 194, 234, 0.20), transparent 28%),
        linear-gradient(135deg, #f5fffd 0%, #eef9ff 48%, #f7fffb 100%);
      color: var(--text);
      font-family: var(--body-font);
      line-height: 1.5;
    }
    body[data-theme="night"] {
      background:
        radial-gradient(circle at 14% 10%, rgba(79, 209, 197, 0.20), transparent 28%),
        radial-gradient(circle at 88% 6%, rgba(59, 130, 196, 0.22), transparent 30%),
        linear-gradient(135deg, #061820 0%, #0a2630 52%, #071d24 100%);
    }
    a { color: #2779aa; text-decoration: none; }
    a:hover { text-decoration: underline; }
    .shell { max-width: 1180px; margin: 0 auto; padding: 24px; }
    .topbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 20px;
      padding: 20px;
      border-bottom: 1px solid var(--line);
      border: 1px solid var(--line);
      border-radius: 18px;
      position: relative;
      background:
        linear-gradient(135deg, rgba(255, 255, 255, 0.92), rgba(238, 252, 251, 0.88));
      box-shadow: var(--shadow);
      backdrop-filter: blur(14px);
    }
    body[data-theme="night"] .topbar {
      background:
        linear-gradient(135deg, rgba(13, 42, 50, 0.92), rgba(8, 33, 43, 0.88));
    }
    .topbar::after, .stat::after, .card::after, .empty::after, .errors::after {
      content: "";
      position: absolute;
      inset: 6px;
      border: 1px dashed var(--lace);
      border-radius: inherit;
      pointer-events: none;
      opacity: 0.78;
    }
    h1 {
      margin: 0;
      font-size: 32px;
      line-height: 1.2;
      letter-spacing: 0;
      color: var(--text);
      font-weight: 800;
      font-family: var(--title-font);
    }
    .subline { margin-top: 8px; color: var(--muted); font-size: 14px; }
    .button {
      min-height: 44px;
      padding: 0 18px;
      border: 0;
      border-radius: 999px;
      background: linear-gradient(135deg, var(--accent), var(--accent-dark));
      color: #fff;
      font-size: 15px;
      font-weight: 700;
      cursor: pointer;
      box-shadow: 0 10px 24px rgba(79, 195, 189, 0.24);
    }
    .top-actions { display: flex; gap: 10px; flex-wrap: wrap; justify-content: flex-end; align-items: center; }
    .theme-toggle {
      width: 44px;
      height: 44px;
      display: grid;
      place-items: center;
      padding: 0;
      border: 1px solid var(--line);
      border-radius: 50%;
      background: var(--panel);
      color: var(--text);
      font-size: 20px;
      font-weight: 700;
      cursor: pointer;
      box-shadow: 0 8px 20px rgba(47, 143, 200, 0.08);
    }
    .theme-toggle:hover { transform: translateY(-1px); }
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
      border-radius: 14px;
      padding: 14px 16px;
      position: relative;
      box-shadow: 0 8px 22px rgba(47, 143, 200, 0.08);
    }
    .stat span { display: block; color: var(--muted); font-size: 13px; }
    .stat strong { display: block; margin-top: 4px; font-size: 24px; line-height: 1.2; }
    .toolbar {
      display: grid;
      grid-template-columns: minmax(220px, 1fr) 96px auto;
      gap: 12px;
      align-items: center;
      margin: 18px 0;
    }
    .search {
      width: 100%;
      height: 42px;
      border: 1px solid var(--line);
      border-radius: 999px;
      padding: 0 14px;
      font-size: 15px;
      background: var(--panel);
      color: var(--text);
    }
    .search::placeholder { color: var(--muted); }
    .category-filter { position: relative; }
    .category-button {
      width: 96px;
      height: 48px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      border: 1px solid var(--line);
      border-radius: 999px;
      background: var(--panel);
      color: var(--text);
      font-size: 14px;
      font-weight: 800;
      cursor: pointer;
      box-shadow: 0 8px 20px rgba(47, 143, 200, 0.08);
    }
    .category-button::after {
      content: "⌄";
      color: var(--muted);
      font-size: 13px;
      line-height: 1;
    }
    .category-menu {
      position: absolute;
      z-index: 10;
      right: 0;
      top: calc(100% + 8px);
      min-width: 132px;
      display: grid;
      gap: 6px;
      padding: 8px;
      border: 1px solid var(--line);
      border-radius: 16px;
      background: var(--panel);
      box-shadow: var(--shadow);
      backdrop-filter: blur(14px);
    }
    .category-menu[hidden] { display: none; }
    .category-option {
      min-height: 34px;
      border: 0;
      border-radius: 999px;
      background: transparent;
      color: var(--text);
      cursor: pointer;
      font-size: 14px;
      text-align: left;
      padding: 0 10px;
    }
    .category-option.active {
      background: var(--accent-soft);
      color: var(--accent-dark);
      font-weight: 800;
    }
    .links { display: flex; gap: 10px; flex-wrap: wrap; justify-content: flex-end; }
    .links a {
      display: inline-flex;
      align-items: center;
      min-height: 36px;
      border: 1px solid var(--line);
      border-radius: 999px;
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
      border-radius: 16px;
      padding: 16px;
      position: relative;
      box-shadow: 0 10px 26px rgba(47, 143, 200, 0.08);
    }
    .rank {
      width: 42px;
      height: 42px;
      display: grid;
      place-items: center;
      border-radius: 12px;
      background: #e8f8fb;
      color: var(--warn);
      font-weight: 700;
      font-size: 18px;
    }
    body[data-theme="night"] .rank { background: rgba(79, 209, 197, 0.12); }
    .card h2 {
      margin: 0;
      font-size: 18px;
      line-height: 1.35;
      letter-spacing: 0;
      font-family: var(--title-font);
      font-weight: 800;
    }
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
    .keyword { color: #237f7a; background: var(--accent-soft); }
    body[data-theme="night"] .keyword { color: #9af3e6; }
    .articles { margin: 12px 0 0; padding: 0; list-style: none; display: grid; gap: 8px; }
    .article-meta { color: var(--muted); font-size: 12px; margin-left: 4px; }
    .score { text-align: right; }
    .score strong { display: block; color: var(--accent-dark); font-size: 24px; line-height: 1.2; }
    .score span { color: var(--muted); font-size: 12px; }
    .empty, .errors {
      border: 1px solid var(--line);
      border-radius: 16px;
      background: var(--panel);
      padding: 16px;
      color: var(--muted);
      position: relative;
    }
    .errors { border-color: #f3b4b4; color: var(--danger); margin-top: 16px; }
    .hidden { display: none; }
    @media (max-width: 760px) {
      .shell { padding: 16px; }
      .topbar { display: block; }
      .top-actions { margin-top: 14px; }
      .button { flex: 1; }
      .theme-toggle { flex: 0 0 44px; }
      .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .toolbar { grid-template-columns: minmax(0, 1fr) 96px; }
      .links { justify-content: flex-start; }
      .links { grid-column: 1 / -1; }
      .card { grid-template-columns: 44px minmax(0, 1fr); }
      .score { grid-column: 2; text-align: left; }
    }
  </style>
</head>
<body>
  <main class="shell">
    <header class="topbar">
      <div>
        <h1>欢迎来到 zbo 的信息情报站！</h1>
        <div class="subline" id="subline">打开页面后点击按钮获取最新热点</div>
      </div>
      <div class="top-actions">
        <button class="theme-toggle" id="themeToggle" type="button" aria-label="切换夜间模式">☀</button>
        <button class="button" id="refreshButton" type="button">获取最新热点</button>
      </div>
    </header>
    <section class="stats">
      <div class="stat"><span>原始消息</span><strong id="totalArticles">0</strong></div>
      <div class="stat"><span>纳入统计</span><strong id="filteredArticles">0</strong></div>
      <div class="stat"><span>热点数量</span><strong id="clusterCount">0</strong></div>
      <div class="stat"><span>抓取失败</span><strong id="errorCount">0</strong></div>
    </section>
    <section class="toolbar">
      <input class="search" id="searchInput" type="search" placeholder="搜索标题、来源、关键词">
      <div class="category-filter">
        <button class="category-button" id="categoryButton" type="button" aria-expanded="false">全部</button>
        <div class="category-menu" id="categoryMenu" hidden></div>
      </div>
      <div class="links" id="reportLinks"></div>
    </section>
    <p class="status" id="statusText"></p>
    <section class="hotlist" id="hotlist"></section>
    <section class="errors hidden" id="errors"></section>
  </main>
  <script>
    const state = { clusters: [] };
    const refreshButton = document.querySelector("#refreshButton");
    const themeToggle = document.querySelector("#themeToggle");
    const searchInput = document.querySelector("#searchInput");
    const categoryButton = document.querySelector("#categoryButton");
    const categoryMenu = document.querySelector("#categoryMenu");
    const hotlist = document.querySelector("#hotlist");
    const statusText = document.querySelector("#statusText");
    const errors = document.querySelector("#errors");
    let activeCategory = "全部";

    function applyTheme(theme) {
      document.body.dataset.theme = theme;
      themeToggle.textContent = theme === "night" ? "☾" : "☀";
      themeToggle.setAttribute("aria-label", theme === "night" ? "切换日间模式" : "切换夜间模式");
      themeToggle.setAttribute("title", theme === "night" ? "切换日间模式" : "切换夜间模式");
      themeToggle.setAttribute("aria-pressed", theme === "night" ? "true" : "false");
      try {
        window.localStorage.setItem("hotnews-theme", theme);
      } catch (error) {
        // Some embedded browsers disable localStorage; the toggle should still work.
      }
    }

    function savedTheme() {
      try {
        return window.localStorage.getItem("hotnews-theme") || "day";
      } catch (error) {
        return "day";
      }
    }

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
      renderCategories();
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

    function renderCategories() {
      const categories = ["全部", ...new Set(state.clusters.map((cluster) => cluster.category || "未分类"))];
      if (!categories.includes(activeCategory)) {
        activeCategory = "全部";
      }
      categoryButton.textContent = activeCategory;
      categoryMenu.innerHTML = categories.map((category) => `
        <button class="category-option ${category === activeCategory ? "active" : ""}"
          type="button" data-category="${escapeHtml(category)}">${escapeHtml(category)}</button>
      `).join("");
    }

    function renderCards() {
      const query = searchInput.value.trim().toLowerCase();
      const cards = state.clusters
        .map((cluster, index) => ({ cluster, index }))
        .filter(({ cluster }) => activeCategory === "全部" || cluster.category === activeCategory)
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
    themeToggle.addEventListener("click", () => {
      applyTheme(document.body.dataset.theme === "night" ? "day" : "night");
    });
    categoryButton.addEventListener("click", () => {
      const isOpen = categoryMenu.hidden;
      categoryMenu.hidden = !isOpen;
      categoryButton.setAttribute("aria-expanded", isOpen ? "true" : "false");
    });
    categoryMenu.addEventListener("click", (event) => {
      const option = event.target.closest(".category-option");
      if (!option) return;
      activeCategory = option.dataset.category;
      categoryMenu.hidden = true;
      categoryButton.setAttribute("aria-expanded", "false");
      renderCategories();
      renderCards();
    });
    document.addEventListener("click", (event) => {
      if (event.target.closest(".category-filter")) return;
      categoryMenu.hidden = true;
      categoryButton.setAttribute("aria-expanded", "false");
    });
    searchInput.addEventListener("input", renderCards);
    applyTheme(savedTheme());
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
