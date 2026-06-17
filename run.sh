#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PORT="$(python3 - <<'PY'
import socket

for port in range(8765, 8790):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            continue
        print(port)
        break
else:
    raise SystemExit("没有找到可用端口，请先停止旧的本地网页服务。")
PY
)"

echo
echo "热点网页服务："
echo "http://127.0.0.1:${PORT}/"
echo
echo "打开网页后点击“获取最新热点”即可刷新。"
echo "按 Ctrl+C 可以停止本地网页服务。"
echo

python3 server.py "$PORT"
