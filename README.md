# 每日热点统计工具

一个零依赖 Python 工具，用来抓取多个 RSS/Atom 新闻源，按时间、来源权重和标题相似度统计每日热点。它既能生成 Markdown/HTML/JSON 报告，也能启动一个本地网页服务，在网页端点击按钮获取最新热点。

## 快速开始

一键启动热点网页服务：

```bash
cd /Users/zbo/Documents/Codex/2026-06-16/new-chat/outputs/hotnews-tool
bash run.sh
```

然后打开终端里打印出来的链接，例如：

[http://127.0.0.1:8765/](http://127.0.0.1:8765/)

如果 `8765` 已经被占用，`run.sh` 会自动尝试 `8766`、`8767` 等后续端口。

`run.sh` 会自动执行：

- 启动本地网页服务
- 显示一个固定操作页面
- 在网页端点击“获取最新热点”后抓取最近 24 小时热点
- 可以在网页端通过“信息来源”按钮编辑信息源配置
- 使用 `--insecure` 绕过本机 Python 证书链异常
- 生成 `reports/index.html`、Markdown 和 JSON 报告

停止服务时，在终端按 `Ctrl+C`。

网页端点击“信息来源”后，可以勾选默认信息源，也可以填写自定义 RSS。自定义格式：

```text
名称 | RSS地址 | 分类 | 权重
```

每行一个信息源。默认信息源会自动填入；不修改也可以直接点击“获取最新热点”。

手动运行：

```bash
cd /Users/zbo/Documents/Codex/2026-06-16/new-chat/outputs/hotnews-tool
python3 hotnews.py --config sources.example.json --out reports --hours 24 --top 20 --insecure
```

生成结果会写入：

- `reports/hotnews-YYYY-MM-DD.md`
- `reports/hotnews-YYYY-MM-DD.html`
- `reports/index.html`
- `reports/hotnews-YYYY-MM-DD.json`

打开 `reports/index.html` 就能查看最新热点网页看板。

## 常用命令

```bash
# 统计最近 12 小时，输出前 15 个热点
python3 hotnews.py --config sources.example.json --hours 12 --top 15

# 指定输出目录
python3 hotnews.py --config sources.example.json --out ~/Desktop/hotnews

# 不过滤时间，适合首次测试某个 RSS 源是否可用
python3 hotnews.py --config sources.example.json --all-time

# 如果本机 Python 证书链异常导致 HTTPS 抓取失败
python3 hotnews.py --config sources.example.json --insecure
```

## 接入知乎

知乎热榜已内置为 `zhihu_hotlist` 数据源类型。由于知乎匿名接口可能返回 401，建议把浏览器里的知乎 Cookie 放到环境变量里：

```bash
export ZHIHU_COOKIE='你的知乎 Cookie'
python3 hotnews.py --config sources.zhihu.example.json --all-time --top 20
```

如果你用自建 RSSHub，也可以把知乎配置改成普通 RSS：

```json
{
  "name": "知乎热榜",
  "url": "https://你的-rsshub-实例/zhihu/hotlist",
  "category": "社区",
  "weight": 1.2,
  "enabled": true
}
```

## 配置数据源

复制示例配置后改成自己的：

```bash
cp sources.example.json sources.json
```

配置项说明：

- `name`: 来源名称
- `url`: RSS 或 Atom 地址
- `category`: 分类，会显示在日报里
- `weight`: 来源权重，越大越影响热点指数
- `enabled`: 是否启用
- `type`: 数据源类型，默认是 `rss`；知乎热榜用 `zhihu_hotlist`
- `headers`: 请求时附带的 HTTP 请求头
- `cookie_env`: 从哪个环境变量读取 Cookie
- `limit`: 知乎热榜拉取数量

很多国内平台没有官方 RSS，可以通过 RSSHub、平台开放 API、或你自己的爬虫服务接入。只要最终提供 RSS/Atom 地址，这个工具就能读取。

## 定时运行

macOS/Linux 可以用 cron，例如每天早上 9 点生成日报：

```cron
0 9 * * * cd /Users/zbo/Documents/Codex/2026-06-16/new-chat/outputs/hotnews-tool && /usr/bin/python3 hotnews.py --config sources.json --hours 24
```

## 部署成固定 URL

这个项目已经包含部署所需文件：

- `Procfile`: Heroku Web 进程入口
- `.python-version`: Python 版本
- `requirements.txt`: Python 依赖声明
- `render.yaml`: Render Blueprint 配置

部署后，网页端仍然是点击“获取最新热点”来刷新数据。

### Heroku

Heroku 会通过 `Procfile` 启动：

```bash
cd /Users/zbo/Documents/Codex/2026-06-16/new-chat/outputs/hotnews-tool
git init
git branch -M main
git add .
git commit -m "Deploy hotnews tool"
heroku login
heroku create 你的应用名
git push heroku main
heroku open
```

部署成功后会得到类似这样的固定 URL：

```text
https://你的应用名.herokuapp.com/
```

### Render

Render 会读取 `render.yaml`，也可以在控制台手动创建 Web Service：

- Build Command: `pip install -r requirements.txt`
- Start Command: `python server.py`
- Environment: Python 3.12

部署成功后会得到类似这样的固定 URL：

```text
https://hotnews-tool.onrender.com/
```

### Vercel 说明

Vercel 的 Python 更适合 serverless/WSGI/ASGI 入口；当前项目是长运行 Web 服务，所以更推荐先部署到 Heroku 或 Render。如果后续一定要放 Vercel，需要把 `server.py` 改成 Vercel Functions 或 FastAPI/Flask 的 WSGI/ASGI 形式。

## 后续可扩展

- 接入微博、知乎、B 站、抖音、GitHub Trending 等非 RSS 热榜
- 用大模型给每个热点生成摘要、影响分析和行动建议
- 推送到飞书、企业微信、Telegram、邮件
- 做成网页仪表盘，保留历史趋势和关键词曲线
